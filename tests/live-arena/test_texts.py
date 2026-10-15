import unittest

import helpers  # noqa: F401  (sys.path の設定)
import live_arena  # noqa: F401
from arena_interface.validate import ACTIONS, COMMON_EVENTS, EVENTS
from live_arena import texts
from play_console import messages, render
from play_console.games import get_game

SAMPLE = {
    "player": 0, "target_player": 1, "unit": None, "target": None, "id": 3, "damage": 7, "hp": 93,
    "income": 15, "x": 4, "y": 5, "level": 2, "target_id": 9, "building": "tower",
    "reason": "insufficient_money", "error": "RuntimeError: boom", "winner": 1, "ticks": 120,
}
FIRST_UNIT = {"battlecats": "swordsman", "clash": "soldier"}


def sample_event(game, kind):
    fields = EVENTS[game].get(kind) or COMMON_EVENTS[kind]
    ev = {"tick": 10, "event": kind}
    for f in fields:
        v = SAMPLE[f]
        if f in ("unit", "target"):
            v = FIRST_UNIT[game]
        ev[f] = v
    return ev


class Recorder:
    def __init__(self, policy):
        self.policy, self.seen = policy, []

    def decide(self, obs):
        self.seen.append(obs)
        return self.policy(obs)


def observations(game, at=20):
    """エンジンを回して、tick `at` の判断点での両陣営の観測を得る。"""
    spec = get_game(game)
    sc = spec.make_scenario(spec.default_scenario, seed=1)
    names = ("spawn", "threshold") if game == "battlecats" else ("script", "script")
    bots = [Recorder(spec.make_policy(n, sc, p)) for p, n in enumerate(names)]
    spec.run_match(bots, sc)
    pair = []
    for b in bots:
        pair.append(next(o for o in b.seen if o["tick"] >= at))
    return pair, spec.catalog(sc)


def all_actions(game):
    if game == "battlecats":
        return [{"action": "spawn", "unit": u} for u in messages.UNIT_NAMES[game]] + [
            {"action": "upgrade_income"}, {"action": "wait"}]
    return ([{"action": "build", "building": b, "x": 3, "y": 4} for b in ("tower", "mine", "wall")]
            + [{"action": "upgrade", "building_id": 5}]
            + [{"action": "train", "unit": u} for u in messages.UNIT_NAMES[game]]
            + [{"action": "deploy", "unit": u, "x": 6, "y": 7} for u in messages.UNIT_NAMES[game]]
            + [{"action": "wait"}])


def record(**kw):
    base = {"decision_id": "t10p0", "player": 0, "operator": "agent", "mode": "sync", "obs_tick": 10,
            "exec_tick": 10, "proposal": {"action": "spawn", "unit": "archer"},
            "action": {"action": "spawn", "unit": "archer"}, "decided_by": "agent", "human_involved": False,
            "latency_ms": 12, "error": None, "notes_delivered": [], "valid": True, "reason": None,
            "action_seq": 4}
    base.update(kw)
    return base


class EventTextTests(unittest.TestCase):
    def test_every_event_kind_is_spectator_japanese(self):
        for game in ("battlecats", "clash"):
            kinds = list(EVENTS[game]) + list(COMMON_EVENTS)
            for kind in kinds:
                ev = sample_event(game, kind)
                text = texts.event_text(game, ev, None)
                with self.subTest(game=game, kind=kind):
                    self.assertNotIn("出来事:", text)
                    self.assertNotIn("あなた", text)
                    self.assertNotIn("相手", text)
                    if "player" in ev:
                        self.assertTrue(text.startswith("先手: "), text)
                    self.assertNotIn("{", text)

    def test_target_side_is_spectator_label(self):
        ev = sample_event("battlecats", "base_hit")
        self.assertIn("後手の基地", texts.event_text("battlecats", ev, None))
        ev = {"tick": 3, "event": "destroyed", "player": 1, "building": "wall", "id": 8}
        self.assertIn("先手の壁", texts.event_text("clash", ev, None))

    def test_names_match_play_console_catalog(self):
        for game in ("battlecats", "clash"):
            for unit, name in messages.UNIT_NAMES[game].items():
                ev = {"tick": 1, "event": "death", "player": 1, "unit": unit}
                self.assertIn(name, texts.event_text(game, ev, None))
        for b, name in messages.BUILDING_NAMES.items():
            ev = {"tick": 1, "event": "build", "player": 0, "building": b, "id": 2, "x": 1, "y": 1}
            self.assertIn(name, texts.event_text("clash", ev, None))
        ev = {"tick": 1, "event": "invalid_action", "player": 0, "reason": "unit_limit"}
        self.assertIn(messages.REASON_TEXT["unit_limit"], texts.event_text("battlecats", ev, None))

    def test_upgrade_uses_state_hint_for_building_name(self):
        pair, _ = observations("clash")
        hall = pair[1]["my_buildings"][0]
        ev = {"tick": 1, "event": "upgrade", "player": 1, "id": hall["id"], "level": 2}
        self.assertIn(messages.BUILDING_NAMES[hall["type"]], texts.event_text("clash", ev, pair))
        self.assertIn("建物", texts.event_text("clash", ev, None))

    def test_match_end_variants(self):
        ev = {"tick": 9, "event": "match_end", "winner": 0, "ticks": 9}
        self.assertIn("先手の勝ち", texts.event_text("battlecats", ev, None))
        self.assertIn("引き分け", texts.event_text("battlecats", dict(ev, winner=None), None))
        self.assertIn("後手が投了", texts.event_text("battlecats", dict(ev, stopped_by=1), None))
        self.assertIn("打ち切り", texts.event_text("clash", dict(ev, winner=None, aborted=True), None))


class CauseTextTests(unittest.TestCase):
    def test_cause_labels(self):
        self.assertEqual(texts.cause_text({"event": "match_end", "cause": {"action_seq": None}}), "行動に由来しない")
        self.assertEqual(texts.cause_text({"event": "spawn"}), "行動に由来しない")
        t = texts.cause_text({"event": "base_hit", "cause": {"action_seq": 3, "unit_id": 7}}, "t10p0")
        self.assertIn("t10p0", t)
        self.assertIn("ユニット ID 7", t)
        t = texts.cause_text({"event": "hit", "cause": {"action_seq": 1, "building_id": 4}}, "t5p1")
        self.assertIn("建物 ID 4", t)
        self.assertEqual(texts.cause_text({"event": "hit", "cause": {"action_seq": 1}}, None), "行動に由来しない")


class ActionTextTests(unittest.TestCase):
    def test_every_action_uses_play_console_names(self):
        for game in ("battlecats", "clash"):
            seen = set()
            for a in all_actions(game):
                text = texts.action_text(game, a)
                seen.add(a["action"])
                with self.subTest(game=game, action=a):
                    self.assertIn(messages.ACTION_TEXT[game][a["action"]], text)
                    for key in ("unit",):
                        if key in a:
                            self.assertIn(messages.UNIT_NAMES[game][a[key]], text)
                    if "building" in a:
                        self.assertIn(messages.BUILDING_NAMES[a["building"]], text)
                    if "x" in a:
                        self.assertIn("x=", text)
            self.assertEqual(seen, set(ACTIONS[game]))

    def test_malformed_action(self):
        self.assertIn("形式", texts.action_text("battlecats", "nope"))
        self.assertIn("形式", texts.action_text("clash", {"action": "build"}))


class DecisionTextTests(unittest.TestCase):
    EXPECTED = {
        "agent": "エージェント", "human": "人間",
        "approved": "エージェント提案・人間が承認",
        "replaced": "エージェント提案・人間が差し替え",
        "changed_to_wait": "エージェント提案・人間が待機に変更",
        "timeout_executed": "エージェント提案・承認の期限切れで実行",
        "timeout_wait": "エージェント提案・承認の期限切れで待機",
        "late_wait": "応答が間に合わず待機",
        "error_wait": "エージェントのエラーで待機",
        "no_input_wait": "人間の入力がなく待機",
    }

    def test_all_decided_by_texts(self):
        self.assertEqual(set(texts.DECIDED_BY_TEXT), set(self.EXPECTED))
        for by, phrase in self.EXPECTED.items():
            self.assertIn(phrase, texts.DECIDED_BY_TEXT[by])
            t = texts.decision_text("battlecats", record(decided_by=by))
            self.assertIn(phrase, t)
            self.assertIn("tick 10", t)
            self.assertIn("先手", t)

    def test_example_format(self):
        t = texts.decision_text("battlecats", record(action={"action": "spawn", "unit": "swordsman"},
                                                   decided_by="approved", latency_ms=None))
        self.assertTrue(t.startswith("tick 10 先手: 剣士を召喚(エージェント提案・人間が承認)"), t)

    def test_replaced_shows_proposal_and_player(self):
        t = texts.decision_text("clash", record(player=1, decided_by="replaced",
                                               proposal={"action": "train", "unit": "soldier"},
                                               action={"action": "train", "unit": "archer"}))
        self.assertIn("後手", t)
        self.assertIn("兵士", t)
        self.assertIn("弓兵", t)

    def test_latency_error_and_obs_tick(self):
        t = texts.decision_text("battlecats", record(latency_ms=250, decided_by="error_wait",
                                                    error="RuntimeError: boom", obs_tick=5,
                                                    action={"action": "wait"}))
        self.assertIn("250ms", t)
        self.assertIn("RuntimeError: boom", t)
        self.assertIn("tick 5", t)

    def test_invalid_reason_matches_play_console(self):
        pair, cat = observations("battlecats")
        action = {"action": "spawn", "unit": "shield"}
        rec = record(action=action, valid=False, reason="insufficient_money")
        expected = messages.describe_invalid("battlecats", "insufficient_money", action, pair[0], cat, 30)
        self.assertIn(expected, texts.decision_text("battlecats", rec, obs=pair[0], cat=cat, money=30))
        plain = messages.describe_invalid("battlecats", "insufficient_money", action, None, None, None)
        self.assertIn(plain, texts.decision_text("battlecats", rec))

    def test_accepts_object_record(self):
        class R:
            pass
        r = R()
        for k, v in record(decided_by="human").items():
            setattr(r, k, v)
        self.assertIn("人間", texts.decision_text("battlecats", r))


class InterventionTextTests(unittest.TestCase):
    def test_kinds(self):
        cases = [
            (("operator", {"player": 0, "operator": "agent_approval"}), ["先手", "エージェント+承認"]),
            (("mode", {"mode": "realtime"}), ["リアルタイム"]),
            (("speed", {"speed": "max"}), ["最速"]),
            (("speed", {"speed": "2x"}), ["2x"]),
            (("pause", {}), ["一時停止"]),
            (("resume", {}), ["再開"]),
            (("step", {}), ["コマ送り"]),
            (("next_decision", {}), ["次の判断点"]),
            (("end", {}), ["終了"]),
            (("reserve", {"player": 1, "action": {"action": "spawn", "unit": "archer"}}), ["後手", "弓兵を召喚", "予約"]),
            (("cancel_reservation", {"player": 0}), ["先手", "予約", "取り消"]),
            (("approval", {"player": 0, "choice": "approve", "action": {"action": "wait"}}), ["先手", "承認"]),
            (("approval", {"player": 0, "choice": "replace", "action": {"action": "upgrade_income"}}), ["差し替え", "収入アップ"]),
            (("approval", {"player": 0, "choice": "wait", "action": {"action": "wait"}}), ["待機に変更"]),
            (("note", {"player": 1, "note_id": 3, "text": "守りを固めて"}), ["後手", "指示メモ", "守りを固めて"]),
        ]
        for (kind, data), words in cases:
            t = texts.intervention_text(kind, data, game="battlecats")
            for w in words:
                self.assertIn(w, t, (kind, data))

    def test_unknown_kind(self):
        self.assertIn("zzz", texts.intervention_text("zzz", {}))


class BoardTests(unittest.TestCase):
    def test_board_lines_match_play_console(self):
        for game in ("battlecats", "clash"):
            pair, cat = observations(game)
            self.assertEqual(texts.render_spectator_board(game, pair[0], cat),
                             render.render_board(game, pair[0], cat, 0))

    def test_legend_uses_first_second(self):
        for game in ("battlecats", "clash"):
            legend = texts.spectator_legend(game)
            self.assertIn("大文字=先手", legend)
            self.assertIn("小文字=後手", legend)
            self.assertNotIn("あなた", legend)
            self.assertNotIn("相手", legend)
            for sym in render.UNIT_SYMBOLS[game].values():
                self.assertIn(f"{sym}=", legend)


class StatusTests(unittest.TestCase):
    RUN = {"tick": 20, "max_ticks": 200, "mode": "sync", "speed": "1x", "run_state": "paused"}

    def test_status_lines_show_both_sides(self):
        for game in ("battlecats", "clash"):
            pair, cat = observations(game)
            lines = texts.status_lines(game, pair, cat, self.RUN)
            joined = "\n".join(lines)
            self.assertIn("同期", joined)
            self.assertIn("1x", joined)
            self.assertIn("一時停止", joined)
            self.assertIn("tick 20 / 200", joined)
            for p, label in ((0, "先手"), (1, "後手")):
                line = next(ln for ln in lines if ln.startswith(label))
                o = pair[p]
                self.assertIn(f"資金 {o['money']}円", line)
                self.assertIn(f"収入 {o['income']}", line)
                self.assertIn(f"基地HP {o['my_base_hp']}", line)
                if game == "clash":
                    self.assertIn(f"訓練済み {o['trained']}体", line)
                else:
                    self.assertNotIn("訓練済み", line)

    def test_run_states(self):
        pair, cat = observations("battlecats")
        for state in ("idle", "paused", "running", "stepping", "to_decision", "holding", "finished"):
            joined = "\n".join(texts.status_lines("battlecats", pair, cat, dict(self.RUN, run_state=state)))
            self.assertIn(texts.RUN_STATE_TEXT[state], joined)
        joined = "\n".join(texts.status_lines("battlecats", pair, cat,
                                              dict(self.RUN, mode="realtime", speed="max")))
        self.assertIn("リアルタイム", joined)
        self.assertIn("最速", joined)


class ResultTextTests(unittest.TestCase):
    def test_result(self):
        s = {"winner": 1, "ticks": 120, "base_hp": [0, 300], "money": [10, 20], "damage_dealt": [5, 6],
             "action_count": 30, "invalid_actions": 2}
        t = texts.result_text("battlecats", s, aborted=False)
        self.assertIn("後手の勝ち", t)
        self.assertIn("120", t)
        self.assertIn("先手 0 / 後手 300", t)
        self.assertNotIn("打ち切", t)
        t = texts.result_text("clash", dict(s, winner=None, destruction_pct=[10, 20]), aborted=True)
        self.assertIn("引き分け", t)
        self.assertIn("打ち切", t)
        self.assertIn("先手 10% / 後手 20%", t)


if __name__ == "__main__":
    unittest.main()
