"""本物のにゃんこ型エンジンのための契約の追加(無効理由 spawn_cooldown・観測の spawn_cooldowns・サマリーの追加指標)。

列挙値(無効理由・終わり方)の追加で版は MINOR を上げる(0.2)。0.1 のデータは引き続き受け入れる。
追加項目が無いデータの検証結果は変わらない。
"""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import SCHEMA_VERSION, validate as v  # noqa: E402

SAMPLES = ROOT / "arena-interface" / "samples"

BC_OBS = {"game": "battlecats", "tick": 0, "player": 0, "money": 150, "income": 10, "my_base_hp": 1000,
          "enemy_base_hp": 1000, "my_units": [], "enemy_units": [],
          "available_actions": ["spawn", "upgrade_income", "wait"]}
BC_SUM = {"schema_version": "0.2", "game": "battlecats", "winner": 0, "ticks": 30, "seed": 3,
          "action_count": 10, "invalid_actions": 2, "invalid_action_rate": 0.2, "damage_dealt": [100, 20],
          "money": [10, 40], "base_hp": [500, 0]}
CL_SUM = dict(BC_SUM, game="clash", destruction_pct=[12.5, 100])
del CL_SUM["base_hp"]

STAT = {"spawned": 3, "lost": 1, "kills": 2, "damage_dealt": 40, "damage_taken": 30}
UNIT_STATS = [{u: dict(STAT) for u in v.UNITS["battlecats"]}, {u: dict(STAT) for u in v.UNITS["battlecats"]}]
METRICS = {"base_damage_dealt": [100, 0], "unit_damage_dealt": [0, 20], "money_earned": [300, 280],
           "money_spent": [290, 240], "units_spawned": [9, 8], "units_lost": [3, 9], "kills": [9, 3],
           "resource_efficiency": [0.3448, 0.0833], "invalid_reasons": [{"spawn_cooldown": 2}, {}],
           "unit_stats": UNIT_STATS, "end_reason": "base_destroyed"}


def _lines(game):
    text = (SAMPLES / f"replay_{game}.jsonl").read_text(encoding="utf-8")
    return [json.loads(s) for s in text.splitlines() if s.strip()]


class ReasonTests(unittest.TestCase):
    def test_spawn_cooldown_is_a_reason(self):
        self.assertIn("spawn_cooldown", v.INVALID_REASONS)
        self.assertEqual(v.INVALID_REASONS.index("spawn_cooldown"), 12)  # 既存の並びは変えず末尾に足した(0.2)。以降の追加はその後ろ
        ev = {"tick": 4, "event": "invalid_action", "player": 0, "reason": "spawn_cooldown"}
        self.assertEqual(v.validate_event(ev), [])
        self.assertEqual(v.validate_event(ev, "clash"), [])

    def test_unknown_reason_still_rejected(self):
        ev = {"tick": 4, "event": "invalid_action", "player": 0, "reason": "cooldown"}
        self.assertTrue(v.validate_event(ev))

    def test_end_reasons(self):
        self.assertEqual(v.END_REASONS, ("base_destroyed", "max_ticks", "stopped", "aborted"))


class SpawnCooldownsTests(unittest.TestCase):
    def test_valid(self):
        for cds in ({}, {"swordsman": 0}, {"swordsman": 0, "shield": 12, "archer": 3}):
            self.assertEqual(v.validate_spawn_cooldowns(cds), [], cds)
            self.assertEqual(v.validate_observation(dict(BC_OBS, spawn_cooldowns=cds)), [], cds)
        self.assertEqual(v.validate_spawn_cooldowns({"soldier": 1}, "clash"), [])

    def test_invalid(self):
        for cds in (None, [], [0, 0, 0], "x", 3, {"swordsman": -1}, {"swordsman": 1.0}, {"swordsman": True},
                    {"swordsman": "2"}, {"swordsman": None}, {"knight": 1}, {"soldier": 1}, {0: 1}):
            self.assertTrue(v.validate_spawn_cooldowns(cds), repr(cds))
            self.assertTrue(v.validate_observation(dict(BC_OBS, spawn_cooldowns=cds)), repr(cds))

    def test_without_key_unchanged(self):
        self.assertEqual(v.validate_observation(BC_OBS), [])
        bad = dict(BC_OBS, player=2)
        self.assertEqual(v.validate_observation(bad), v.validate_observation(dict(bad, spawn_cooldowns={})))


class SummaryMetricsTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(v.validate_summary_metrics(METRICS), [])
        self.assertEqual(v.validate_summary(dict(BC_SUM, **METRICS)), [])
        for r in v.END_REASONS:
            self.assertEqual(v.validate_summary(dict(BC_SUM, end_reason=r)), [], r)
        self.assertEqual(v.validate_summary(dict(BC_SUM, resource_efficiency=[0, 1.5])), [])
        self.assertEqual(v.validate_summary(dict(BC_SUM, invalid_reasons=[{}, {r: 1 for r in v.INVALID_REASONS}])), [])
        self.assertEqual(v.validate_summary(dict(BC_SUM, unit_stats=[{}, {}])), [])
        clash_stats = [{"soldier": dict(STAT)}, {"archer": dict(STAT)}]
        self.assertEqual(v.validate_summary(dict(CL_SUM, unit_stats=clash_stats), "clash"), [])

    def test_each_key_only_when_present(self):
        for k in METRICS:
            self.assertEqual(v.validate_summary_metrics({k: METRICS[k]}), [], k)
        self.assertEqual(v.validate_summary_metrics({}), [])
        self.assertEqual(v.validate_summary_metrics(BC_SUM), [])

    def test_bad_pairs(self):
        for k in v.SUMMARY_PAIR_INTS:
            for x in ([1], [1, 2, 3], [-1, 0], [1.5, 0], [True, 0], [0, None], "1,2", None, {"0": 1}):
                self.assertTrue(v.validate_summary(dict(BC_SUM, **{k: x})), (k, x))
        for x in ([-0.1, 0], [0, "1"], [True, 0], [1], None, 0.5):
            self.assertTrue(v.validate_summary(dict(BC_SUM, resource_efficiency=x)), repr(x))

    def test_bad_invalid_reasons(self):
        for x in ({}, [{}], [{}, {}, {}], [{"cooldown": 1}, {}], [{"spawn_cooldown": -1}, {}],
                  [{"spawn_cooldown": 1.0}, {}], [{"spawn_cooldown": True}, {}], [[], {}], None):
            self.assertTrue(v.validate_summary(dict(BC_SUM, invalid_reasons=x)), repr(x))

    def test_bad_unit_stats(self):
        bads = ({}, [{}], [{}, {}, {}], [{"knight": dict(STAT)}, {}], [{"swordsman": 3}, {}],
                [{"swordsman": dict(STAT, kills=-1)}, {}], [{"swordsman": dict(STAT, lost=1.0)}, {}],
                [{"swordsman": dict(STAT, spawned=True)}, {}],
                [{"swordsman": {k: x for k, x in STAT.items() if k != "damage_taken"}}, {}], None)
        for x in bads:
            self.assertTrue(v.validate_summary(dict(BC_SUM, unit_stats=x)), repr(x))
        self.assertTrue(v.validate_summary(dict(CL_SUM, unit_stats=UNIT_STATS), "clash"))  # 種類はゲームごと

    def test_bad_end_reason(self):
        for x in ("finished", "", None, 0, ["max_ticks"]):
            self.assertTrue(v.validate_summary(dict(BC_SUM, end_reason=x)), repr(x))

    def test_errors_name_the_key(self):
        errs = v.validate_summary(dict(BC_SUM, kills=[1]))
        self.assertTrue(any("kills" in e for e in errs), errs)

    def test_old_summaries_ignore_metrics(self):
        # 0.1 以前のサマリーでは追加指標は未知の項目のまま(適合と定めていたデータを拒否しない)
        for ver in ("0.0", "0.1"):
            for k, x in (("unit_stats", {"archer": {"spawned": 3}}), ("end_reason", "finished"), ("kills", [1])):
                self.assertEqual(v.validate_summary(dict(BC_SUM, schema_version=ver, **{k: x})), [], (ver, k))
        self.assertTrue(v.validate_summary(dict(BC_SUM, schema_version="0.2", end_reason="finished")))
        self.assertTrue(v.validate_summary_metrics(dict(BC_SUM, schema_version="0.1", end_reason="finished")))

    def test_without_keys_unchanged(self):
        self.assertEqual(v.validate_summary(BC_SUM), [])
        self.assertEqual(v.validate_summary(CL_SUM, "clash"), [])
        bad = dict(BC_SUM, winner=2)
        self.assertEqual(len(v.validate_summary(bad)), 1)

    def test_replay_summary_with_metrics(self):
        lines = _lines("battlecats")
        lines[-1] = dict(lines[-1], schema_version="0.2", **METRICS)
        self.assertEqual(v.validate_replay(lines), [])
        lines[-1] = dict(lines[-1], end_reason="nope")
        self.assertTrue(v.validate_replay(lines))


class VersionTests(unittest.TestCase):
    def test_minor_raised_for_new_enum_values(self):
        # 0.2 で MINOR を上げた。以降の追加(0.3)でも MAJOR は 0 のまま、0.2 は受け入れ続ける
        self.assertEqual(SCHEMA_VERSION, "0.3")

    def test_old_data_still_accepted(self):
        for ver in ("0.0", "0.1", "0.2"):
            self.assertEqual(v.validate_summary(dict(BC_SUM, schema_version=ver)), [], ver)
            _, game = v.validate_replay_line({"type": "header", "schema_version": ver, "game": "battlecats", "seed": 1})
            self.assertEqual(game, "battlecats")
        self.assertTrue(v.validate_summary(dict(BC_SUM, schema_version="0.4")))

    def test_bundled_samples_still_valid(self):
        for game in ("battlecats", "clash"):
            obs = json.loads((SAMPLES / f"observation_{game}.json").read_text(encoding="utf-8"))
            self.assertEqual(v.validate_observation(obs, game), [])
            self.assertEqual(v.validate_replay(_lines(game)), [])
        for game in ("battlecats", "clash"):
            doc = json.loads((SAMPLES / f"rule_bot_{game}.json").read_text(encoding="utf-8"))
            self.assertEqual(v.validate_rule_bot(doc), [])


if __name__ == "__main__":
    unittest.main()
