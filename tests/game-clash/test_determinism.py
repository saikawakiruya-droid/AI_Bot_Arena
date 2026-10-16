"""決定性・左右対称・性能のテスト(要件 6.5, 8.2, 8.3, 8.4, 15.8、設計 Testing Strategy の test_determinism.py)。

同じシナリオ・シード・ボットなら指紋(イベント・状態・サマリー・行動)が一致し、シードだけ変えると
イベントが異なる試合があり、同じスクリプトを左右で入れ替えると(揺らぎを除けば)建物と移動が左右反転になり、
基本シナリオの1試合が2秒以内に終わることを確かめる。
"""
import dataclasses
import time
import unittest
from unittest import mock

import helpers  # noqa: F401  sys.path の設定
from helpers import Raider, Turtle, drive, fingerprint

from agent_mock import AgentMock, ClashScriptPolicy, FixedPolicy, RandomPolicy  # noqa: E402
from clash_bots import PRESETS, make_preset  # noqa: E402
from clash_engine import Match, SCENARIOS, catalog, rules, run_match  # noqa: E402

WAIT = {"action": "wait"}


def pairs():
    yield "raider", lambda: [AgentMock(Raider()), AgentMock(Raider())]
    yield "raider_turtle", lambda: [AgentMock(Raider()), AgentMock(Turtle())]
    yield "random", lambda: [AgentMock(RandomPolicy("clash", 1)), AgentMock(RandomPolicy("clash", 2))]
    yield "script", lambda: [AgentMock(ClashScriptPolicy()), AgentMock(ClashScriptPolicy())]


def mirrored_state(st, width):
    """状態を左右反転して陣営を入れ替えたもの(ID は並びの比較から外す)。"""
    def sw(pair):
        return [pair[1], pair[0]]
    return {
        "tick": st["tick"], "money": sw(st["money"]), "base_hp": sw(st["base_hp"]), "income": sw(st["income"]),
        "trained_units": sw(st["trained_units"]),
        "units": sorted((1 - u["owner"], u["type"], width - 1 - u["x"], u["y"], u["hp"]) for u in st["units"]),
        "buildings": sorted((1 - b["owner"], b["type"], width - 1 - b["x"], b["y"], b["hp"], b["level"])
                            for b in st["buildings"]),
    }


def plain_state(st):
    return {
        "tick": st["tick"], "money": st["money"], "base_hp": st["base_hp"], "income": st["income"],
        "trained_units": st["trained_units"],
        "units": sorted((u["owner"], u["type"], u["x"], u["y"], u["hp"]) for u in st["units"]),
        "buildings": sorted((b["owner"], b["type"], b["x"], b["y"], b["hp"], b["level"]) for b in st["buildings"]),
    }


class DeterminismTests(unittest.TestCase):
    def test_same_seed_same_fingerprint(self):
        for label, make in pairs():
            for name in SCENARIOS:
                a, b = run_match(make(), name), run_match(make(), name)
                self.assertEqual(fingerprint(a), fingerprint(b), (label, name))
                c = drive(Match(name, provenance=True), make())
                d = drive(Match(name, provenance=True), make())
                self.assertEqual(fingerprint(c), fingerprint(d), (label, name))

    def test_seed_changes_events(self):
        for label, make in (p for p in pairs() if p[0] in ("raider", "raider_turtle")):
            prints = {}
            for seed in range(1, 6):
                r = run_match(make(), dataclasses.replace(SCENARIOS["basic"], seed=seed))
                prints[seed] = r.events
            differing = [s for s in range(2, 6) if prints[s] != prints[1]]
            self.assertTrue(differing, label)

    def test_seed_is_recorded(self):
        for seed in (1, 42, -3):
            r = run_match([AgentMock(Raider()), AgentMock(Raider())], dataclasses.replace(SCENARIOS["short"], seed=seed))
            self.assertEqual(r.summary["seed"], seed)
            self.assertEqual(r.replay()[0]["seed"], seed)

    def test_bot_latency_does_not_change_result(self):
        class Slow(AgentMock):
            def decide(self, obs):
                if obs["tick"] % 50 == 0:
                    time.sleep(0.001)
                return super().decide(obs)
        fast = run_match([AgentMock(Raider()), AgentMock(Turtle())], "basic")
        slow = run_match([Slow(Raider()), AgentMock(Turtle())], "basic")
        self.assertEqual(fingerprint(fast), fingerprint(slow))


class MirrorTests(unittest.TestCase):
    def test_swapped_scripts_give_mirrored_buildings_and_moves(self):
        """乱数の揺らぎを 0 にして、(A, B) と (B, A) の試合の状態が左右反転・陣営入れ替えで一致する。"""
        with mock.patch.object(rules, "DAMAGE_SPREAD", 0):
            for name in ("basic", "wide"):
                sc = dataclasses.replace(SCENARIOS[name], state_interval=1)
                for a_cls, b_cls in ((Raider, Turtle), (Turtle, Turtle), (Raider, Raider)):
                    ab = run_match([AgentMock(a_cls()), AgentMock(b_cls())], sc)
                    ba = run_match([AgentMock(b_cls()), AgentMock(a_cls())], sc)
                    self.assertEqual(len(ab.states), len(ba.states), (name, a_cls, b_cls))
                    self.assertGreater(len(ab.states), 20)
                    for s1, s2 in zip(ab.states, ba.states):
                        self.assertEqual(mirrored_state(s1, sc.width), plain_state(s2), (name, s1["tick"]))
                    w = ab.summary["winner"]
                    self.assertEqual(ba.summary["winner"], None if w is None else 1 - w)
                    self.assertEqual(ab.summary["destruction_pct"][::-1], ba.summary["destruction_pct"])

    def test_preset_mirror_matches_stay_mirrored_without_spread(self):
        """既定のボット同士(同じボット・基本のカタログ)を揺らぎ 0 で回すと、毎 tick の状態が左右反転・陣営入れ替えで
        自分自身と一致し、引き分けになる。先手・後手の差はダメージの揺らぎの割り当て(攻撃者の ID 順)だけから生じ、
        揺らぎは攻撃者ごとに独立な一様乱数なので、どちらの陣営にも偏らない。"""
        with mock.patch.object(rules, "DAMAGE_SPREAD", 0):
            for name in ("basic", "wide"):
                sc = dataclasses.replace(SCENARIOS[name], state_interval=1)
                for preset in PRESETS:
                    cat = catalog("basic")
                    r = run_match([make_preset(preset, cat), make_preset(preset, cat)], sc)
                    for st in r.states:
                        self.assertEqual(mirrored_state(st, sc.width), plain_state(st), (name, preset, st["tick"]))
                    self.assertIsNone(r.summary["winner"], (name, preset))
                    self.assertTrue(any(e["event"] == "deploy" for e in r.events), (name, preset))

    def test_moves_happen_in_mirror_test(self):
        """左右対称の確認が、建物とユニットの移動を実際に含む試合で行われている。"""
        with mock.patch.object(rules, "DAMAGE_SPREAD", 0):
            r = run_match([AgentMock(Raider()), AgentMock(Turtle())], dataclasses.replace(SCENARIOS["basic"],
                                                                                          state_interval=1))
        xs = {(u["id"], u["x"]) for st in r.states for u in st["units"]}
        self.assertGreater(len(xs), len({i for i, _ in xs}))   # 位置の変わったユニットがある
        self.assertTrue(any(e["event"] == "build" for e in r.events))


class PerformanceTests(unittest.TestCase):
    def test_basic_match_within_two_seconds(self):
        for label, make in pairs():
            bots = make()
            t0 = time.perf_counter()
            r = run_match(bots, "basic")
            elapsed = time.perf_counter() - t0
            self.assertLess(elapsed, 2.0, (label, r.summary["ticks"], elapsed))

    def test_crowded_full_length_match_within_two_seconds(self):
        """両陣営が上限近くまでユニットを出し続け、最大tickまで続く試合でも2秒以内。"""
        sc = dataclasses.replace(SCENARIOS["basic"], start_money=100000)
        with mock.patch.dict(rules.BUILDINGS, {"town_hall": dataclasses.replace(
                rules.BUILDINGS["town_hall"],
                levels=tuple(dataclasses.replace(lv, hp=10 ** 7) for lv in rules.BUILDINGS["town_hall"].levels))}):
            bots = [AgentMock(Turtle()), AgentMock(Turtle())]
            t0 = time.perf_counter()
            r = run_match(bots, sc)
            elapsed = time.perf_counter() - t0
        self.assertEqual(r.summary["ticks"], sc.max_ticks)
        self.assertGreater(min(r.summary["units_spawned"]), 10)
        self.assertLess(elapsed, 2.0, elapsed)


if __name__ == "__main__":
    unittest.main()
