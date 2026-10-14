"""リプレイ再生ビューア(モック)。

方針: 表示専用。戦闘の計算はしない(Pythonエンジンが出した state / event をそのまま写す)。
state の差分から entity の出現・移動・消滅の表示コマンドを作り、event から演出コマンドを作る。
本物の Fabric Mod が受け取る表示プロトコルの形を、Minecraft無しで検証するためのもの。
"""
import json
import sys

from arena_interface.replay import read_jsonl
from arena_interface.validate import validate_replay, assert_valid

LANE = 100


def load_replay(src):
    """パス、または行(dict)のリストを受け取り、契約に適合するか検証して返す。"""
    lines = read_jsonl(src) if isinstance(src, str) else list(src)
    assert_valid(validate_replay(lines))
    return lines


def _pos(game, e):
    return {"position": e["position"]} if game == "battlecats" else {"x": e["x"], "y": e["y"]}


def to_display_commands(replay):
    """リプレイ → 表示コマンド(dict)のリスト。"""
    lines = load_replay(replay)
    game = lines[0]["game"]
    cmds = []
    shown_units, shown_blds = {}, {}
    for ln in lines:
        t = ln["type"]
        if t == "header":
            field = {"lane_length": LANE} if game == "battlecats" else dict(lines[0].get("map", {}))
            cmds.append({"cmd": "init_field", "game": game, "seed": ln["seed"], **field})
        elif t == "state":
            tick = ln["tick"]
            now = {u["id"]: u for u in ln["units"]}
            for uid, u in now.items():
                if uid not in shown_units:
                    cmds.append({"cmd": "spawn_entity", "tick": tick, "id": uid, "owner": u["owner"],
                                 "type": u["type"], **_pos(game, u)})
                elif _pos(game, shown_units[uid]) != _pos(game, u):
                    cmds.append({"cmd": "move_entity", "tick": tick, "id": uid, **_pos(game, u)})
            for uid in set(shown_units) - set(now):
                cmds.append({"cmd": "remove_entity", "tick": tick, "id": uid})
            shown_units = now
            if game == "clash":
                nowb = {b["id"]: b for b in ln["buildings"]}
                for bid, b in nowb.items():
                    if bid not in shown_blds:
                        cmds.append({"cmd": "set_building", "tick": tick, "id": bid, "owner": b["owner"],
                                     "type": b["type"], "x": b["x"], "y": b["y"], "hp": b["hp"], "level": b["level"]})
                    elif (shown_blds[bid]["hp"], shown_blds[bid]["level"]) != (b["hp"], b["level"]):
                        cmds.append({"cmd": "update_building", "tick": tick, "id": bid, "hp": b["hp"], "level": b["level"]})
                for bid in set(shown_blds) - set(nowb):
                    cmds.append({"cmd": "remove_building", "tick": tick, "id": bid})
                shown_blds = nowb
            cmds.append({"cmd": "set_base_hp", "tick": tick, "hp": ln["base_hp"]})
        elif t == "event":
            if ln["event"] in ("hit", "base_hit", "destroyed", "death"):
                cmds.append({"cmd": "effect", "tick": ln["tick"], "kind": ln["event"], "player": ln["player"]})
            elif ln["event"] in ("invalid_action", "bot_error"):
                cmds.append({"cmd": "message", "tick": ln["tick"], "level": "warn", "text": ln["event"]})
        elif t == "summary":
            cmds.append({"cmd": "show_result", "winner": ln["winner"], "ticks": ln["ticks"]})
    return cmds


def render_ascii(state, game, header=None):
    """1つの state を文字で描く。先手=大文字、後手=小文字。"""
    if game == "battlecats":
        cols = 50
        row = ["."] * cols
        for u in state["units"]:
            c = u["type"][0].upper() if u["owner"] == 0 else u["type"][0].lower()
            row[min(cols - 1, int(u["position"] * cols / (LANE + 1)))] = c
        return f"t={state['tick']:>4} HP {state['base_hp'][0]:>4}|{''.join(row)}|{state['base_hp'][1]:<4}"
    m = (header or {}).get("map", {"width": 20, "height": 12})
    grid = [["." for _ in range(m["width"])] for _ in range(m["height"])]
    sym = {"town_hall": "H", "tower": "T", "mine": "M", "wall": "W"}
    for b in state["buildings"]:
        if b["hp"] > 0 or b["type"] == "town_hall":
            c = sym[b["type"]]
            grid[b["y"]][b["x"]] = c if b["owner"] == 0 else c.lower()
    for u in state["units"]:
        c = u["type"][0].upper() if u["owner"] == 0 else u["type"][0].lower()
        grid[u["y"]][u["x"]] = "*" if grid[u["y"]][u["x"]] != "." else c
    head = f"t={state['tick']} money={state['money']} town_hp={state['base_hp']}"
    return head + "\n" + "\n".join("".join(r) for r in grid)


def play(replay, out=None, every=5):
    """state を every 個おきに描画して out に書く。描画したフレーム数を返す。"""
    out = out or sys.stdout
    lines = load_replay(replay)
    game, n, k = lines[0]["game"], 0, 0
    for ln in lines:
        if ln["type"] == "state":
            if k % every == 0:
                out.write(render_ascii({a: b for a, b in ln.items() if a != "type"}, game, lines[0]) + "\n")
                n += 1
            k += 1
        elif ln["type"] == "summary":
            out.write("result: " + json.dumps({"winner": ln["winner"], "ticks": ln["ticks"]}) + "\n")
    return n


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="リプレイ(JSONL)をASCIIで再生するモック")
    ap.add_argument("replay")
    ap.add_argument("--every", type=int, default=5)
    a = ap.parse_args()
    play(a.replay, every=a.every)
