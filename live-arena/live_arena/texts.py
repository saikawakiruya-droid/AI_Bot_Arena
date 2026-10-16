"""観戦者視点(先手/後手)の日本語の文言と盤面。

名前は play-console のカタログ(UNIT_NAMES, BUILDING_NAMES, ACTION_TEXT, REASON_TEXT)、イベント文は
play-console の EVENT_TEXT のテンプレートに「先手/後手」を入れて作る。無効な行動の説明は
play-console の describe_invalid をそのまま使う。盤面は play-console の render_board(先手の視点)。
play-console のコードは変えない。
"""
from arena_interface.validate import validate_action
from play_console import render
from play_console.messages import (
    ACTION_TEXT, BUILDING_NAMES, EVENT_TEXT, REASON_TEXT, UNIT_NAMES, describe_invalid)

SIDE_NAMES = ("先手", "後手")

OPERATOR_TEXT = {"agent": "エージェント", "human": "人間", "agent_approval": "エージェント+承認"}
MODE_TEXT = {"sync": "同期", "realtime": "リアルタイム"}
RUN_STATE_TEXT = {
    "idle": "試合なし", "paused": "一時停止", "running": "再生中", "stepping": "コマ送り中",
    "to_decision": "次の判断点へ進行中", "holding": "判断待ち", "finished": "終了",
}
# 誰が決めたか(DecisionRecord.decided_by)
DECIDED_BY_TEXT = {
    "agent": "エージェント",
    "human": "人間",
    "approved": "エージェント提案・人間が承認",
    "replaced": "エージェント提案・人間が差し替え",
    "changed_to_wait": "エージェント提案・人間が待機に変更",
    "timeout_executed": "エージェント提案・承認の期限切れで実行",
    "timeout_wait": "エージェント提案・承認の期限切れで待機",
    "late_wait": "エージェントの応答が間に合わず待機",
    "error_wait": "エージェントのエラーで待機",
    "no_input_wait": "人間の入力がなく待機",
}
ENGINE_TEXT = {"mock": "モック", "real": "本物のエンジン"}
APPROVAL_CHOICE_TEXT = {"approve": "承認", "replace": "差し替え", "wait": "待機に変更"}
NO_CAUSE = "行動に由来しない"


def side_name(player):
    return SIDE_NAMES[player] if player in (0, 1) else "陣営なし"


def engine_suffix(engine):
    """試合の見出しに足すエンジンの表示。モック(既定)では何も足さない(従来の文言のまま)。"""
    if engine in (None, "mock"):
        return ""
    return f"({ENGINE_TEXT.get(engine, engine)})"


def speed_text(speed):
    return "最速" if speed == "max" else str(speed)


def _get(record, key, default=None):
    if isinstance(record, dict):
        return record.get(key, default)
    return getattr(record, key, default)


# ---- イベント ----

def _find_building(obs, building_id):
    for b in (obs or {}).get("my_buildings") or ():
        if b.get("id") == building_id:
            return b
    return None


def _hint_obs(state_hint, player):
    """state_hint(両陣営の観測の並び、または1つの観測)から player の観測を得る。"""
    if isinstance(state_hint, (list, tuple)):
        return state_hint[player] if player in (0, 1) and len(state_hint) > player else None
    if isinstance(state_hint, dict):
        return state_hint if state_hint.get("player") == player else None
    return None


def _winner_text(ev):
    if ev.get("aborted"):
        return "打ち切り"
    stopped_by = ev.get("stopped_by")
    if stopped_by in (0, 1):
        return f"{side_name(stopped_by)}が投了"
    w = ev.get("winner")
    return "引き分け" if w is None else f"{side_name(w)}の勝ち"


def _event_fields(game, ev, state_hint):
    f = dict(ev)
    units = UNIT_NAMES.get(game, {})
    if "unit" in ev:
        f["unit_name"] = units.get(ev["unit"], str(ev["unit"]))
    if "building" in ev:
        f["building_name"] = BUILDING_NAMES.get(ev["building"], str(ev["building"]))
    elif ev.get("event") == "upgrade":
        b = _find_building(_hint_obs(state_hint, ev.get("player")), ev.get("id"))
        f["building_name"] = BUILDING_NAMES.get(b.get("type"), "建物") if b else "建物"
    if "target_player" in ev:
        f["target_side"] = side_name(ev["target_player"])
    elif ev.get("event") == "destroyed" and ev.get("player") in (0, 1):
        f["target_side"] = side_name(1 - ev["player"])
    if "target" in ev:
        f["target_name"] = units.get(ev["target"], str(ev["target"]))
    if "reason" in ev:
        f["reason_text"] = REASON_TEXT.get(ev["reason"], str(ev["reason"]))
    if ev.get("event") == "match_end":
        f["winner_text"] = _winner_text(ev)
    f.setdefault("count", 1)
    return f


def event_text(game, ev, state_hint=None):
    """エンジンのイベント1件の文。陣営のあるイベントは「先手: 」「後手: 」で始まる。

    state_hint は両陣営の観測の並び(クラクラ型の強化で建物の種類を引くのに使う。無くてもよい)。
    """
    tpl = EVENT_TEXT.get(game, {}).get(ev.get("event"))
    body = None
    if tpl is not None:
        try:
            body = tpl.format(**_event_fields(game, ev, state_hint))
        except (KeyError, IndexError, ValueError):
            body = None
    if body is None:
        body = f"出来事 {ev.get('event')}"
    return f"{side_name(ev['player'])}: {body}" if "player" in ev else body


def cause_text(ev, decision_id=None):
    """イベントの由来の表示: 由来する判断の ID と、関係するユニット・建物の ID。由来しなければ「行動に由来しない」。"""
    cause = ev.get("cause") if isinstance(ev, dict) else None
    if not isinstance(cause, dict) or cause.get("action_seq") is None or decision_id is None:
        return NO_CAUSE
    parts = [f"由来: {decision_id}"]
    if cause.get("unit_id") is not None:
        parts.append(f"ユニット ID {cause['unit_id']}")
    if cause.get("building_id") is not None:
        parts.append(f"建物 ID {cause['building_id']}")
    return parts[0] + (f"({'、'.join(parts[1:])})" if len(parts) > 1 else "")


# ---- 行動・判断 ----

def action_text(game, action):
    """行動の短い日本語(例「剣士を召喚」「防衛塔を建設(x=3, y=4)」)。形式が合わなければその旨。"""
    if not isinstance(action, dict) or validate_action(action, game):
        return "形式の正しくない行動"
    name = action["action"]
    verb = ACTION_TEXT.get(game, {}).get(name, name)
    units = UNIT_NAMES.get(game, {})
    if name in ("spawn", "train"):
        return f"{units.get(action['unit'], action['unit'])}を{verb}"
    if name == "deploy":
        return f"{units.get(action['unit'], action['unit'])}を{verb}(x={action['x']}, y={action['y']})"
    if name == "build":
        b = BUILDING_NAMES.get(action["building"], action["building"])
        return f"{b}を{verb}(x={action['x']}, y={action['y']})"
    if name == "upgrade":
        return f"建物 ID {action['building_id']} を{verb}"
    return verb


def decision_text(game, record, obs=None, cat=None, money=None):
    """判断の記録の文。例「tick 12 先手: 剣士を召喚(エージェント提案・人間が承認)」。

    record は DecisionRecord(または同じ項目の辞書)。無効なら play-console と同じ説明を後ろに足す
    (obs・cat・money があれば必要額などの補足も同じになる)。
    """
    player = _get(record, "player")
    action = _get(record, "action")
    decided_by = _get(record, "decided_by")
    text = (f"tick {_get(record, 'exec_tick')} {side_name(player)}: {action_text(game, action)}"
            f"({DECIDED_BY_TEXT.get(decided_by, str(decided_by))})")
    extra = []
    proposal = _get(record, "proposal")
    if decided_by in ("replaced", "changed_to_wait") and proposal is not None:
        extra.append(f"提案: {action_text(game, proposal)}")
    obs_tick, exec_tick = _get(record, "obs_tick"), _get(record, "exec_tick")
    if obs_tick is not None and obs_tick != exec_tick:
        extra.append(f"tick {obs_tick} の観測に対する判断")
    latency = _get(record, "latency_ms")
    if latency is not None:
        extra.append(f"応答 {latency}ms")
    error = _get(record, "error")
    if error:
        extra.append(f"理由: {error}")
    if extra:
        text += " [" + "、".join(extra) + "]"
    if _get(record, "valid") is False:
        text += " — " + describe_invalid(game, _get(record, "reason"), action, obs, cat, money)
    return text


# ---- 介入 ----

def intervention_text(kind, data, game=None):
    """介入の記録の文。kind は LogEntry.data の type(operator, mode, speed, pause, ...)。"""
    data = data or {}
    who = side_name(data.get("player"))
    if kind == "operator":
        op = data.get("operator")
        return f"{who}の操作者を「{OPERATOR_TEXT.get(op, op)}」に変更"
    if kind == "mode":
        mode = data.get("mode")
        return f"判断モードを「{MODE_TEXT.get(mode, mode)}」に変更"
    if kind == "speed":
        return f"速さを「{speed_text(data.get('speed'))}」に変更"
    if kind == "pause":
        return "一時停止"
    if kind == "resume":
        return "再開"
    if kind == "step":
        return "コマ送り(1tick)"
    if kind == "next_decision":
        return "次の判断点まで進める"
    if kind == "end":
        return "試合の終了を指示"
    if kind == "reserve":
        return f"{who}: {action_text(game, data.get('action'))} を予約"
    if kind == "cancel_reservation":
        return f"{who}: 予約を取り消し"
    if kind == "approval":
        choice = data.get("choice")
        if choice == "replace":
            return f"{who}: 提案を「{action_text(game, data.get('action'))}」に差し替え"
        if choice == "wait":
            return f"{who}: 提案を待機に変更"
        return f"{who}: 提案を承認"
    if kind == "note":
        return f"{who}あての指示メモ(#{data.get('note_id')}): {data.get('text')}"
    return f"介入: {kind}"


# ---- 盤面・状態・結果 ----

def render_spectator_board(game, obs0, cat):
    """盤面の行。play-console の盤面を先手の観測から描いたものと同一。"""
    return render.render_board(game, obs0, cat, 0)


def spectator_legend(game, cat=None):
    """盤面の凡例(大文字=先手、小文字=後手)。兵舎・地形はカタログにあるときだけ載る(play-console と同じ)。"""
    return (render.render_legend(game, cat)
            .replace("大文字=あなた 小文字=相手", "大文字=先手 小文字=後手")
            .replace("あなたが建設できる空きマス", "先手が建設できる空きマス"))


def status_lines(game, obs_pair, cat, run_info):
    """状態の行: 1行目に tick・判断モード・速さ・再生状態、続いて陣営ごとの資金・収入・基地HP(クラクラ型は訓練済み)。"""
    run_info = run_info or {}
    state = run_info.get("run_state")
    mode = run_info.get("mode")
    head = (f"tick {run_info.get('tick')} / {run_info.get('max_ticks')}"
            f"  判断モード: {MODE_TEXT.get(mode, mode)}"
            f"  速さ: {speed_text(run_info.get('speed'))}"
            f"  再生状態: {RUN_STATE_TEXT.get(state, state)}")
    lines = [head]
    every = (cat or {}).get("income_every")
    for p in (0, 1):
        o = obs_pair[p] if obs_pair and len(obs_pair) > p and obs_pair[p] else {}
        line = (f"{side_name(p)}: 資金 {o.get('money')}円 収入 {o.get('income')}/{every}tick"
                f" 基地HP {o.get('my_base_hp')}")
        if game == "clash":
            line += f" 訓練済み {o.get('trained')}体"
        lines.append(line)
    return lines


def _pair(values, fmt="{}"):
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        return "不明"
    return f"先手 {fmt.format(values[0])} / 後手 {fmt.format(values[1])}"


def result_text(game, summary, aborted):
    """試合結果の文(複数行)。打ち切りならその旨を先頭に入れる。"""
    summary = summary or {}
    lines = []
    if aborted:
        lines.append("試合を打ち切りました(打ち切った時点の集計)")
    w = summary.get("winner")
    verdict = "引き分け" if w is None else f"{side_name(w)}の勝ち"
    lines.append(f"結果: {verdict}(終了 tick {summary.get('ticks')})")
    if game == "clash":
        lines.append("建物の破壊率(壊された割合): " + _pair(summary.get("destruction_pct"), "{}%"))
    else:
        lines.append("基地HP: " + _pair(summary.get("base_hp")))
    lines.append("資金: " + _pair(summary.get("money"), "{}円"))
    lines.append("与ダメージ: " + _pair(summary.get("damage_dealt")))
    lines.append(f"行動数 {summary.get('action_count')}(両陣営の合計)、うち無効 {summary.get('invalid_actions')}")
    return "\n".join(lines)
