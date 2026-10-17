"""5.3: モデルごとの集計と JSON・Markdown・判断ごとの記録(JSONL)の保存(サーバーは使わない)。"""
import json
import pathlib
import tempfile
import unittest
from datetime import datetime

import helpers  # noqa: F401  読み込みパスの設定

from arena_runner.metrics import wilson
from llm_agent.bench.plan import BenchConfig, PlannedMatch
from llm_agent.bench.report import (ModelSummary, aggregate, output_paths, render_markdown, report_dict,
                                    write_report)
from llm_agent.bench.run import BenchResult, MatchOutcome
from llm_agent.bot import DecisionRecord
from llm_agent.settings import LlmSettings
from llm_agent.stats import summarize_decisions

NOW = datetime(2026, 10, 17, 9, 8, 7)


def rec(tick, latency, outcome="ok", **kw):
    action = {"action": "wait"} if outcome != "ok" else {"action": "spawn", "unit": "swordsman"}
    return DecisionRecord(tick=tick, outcome=outcome, action=action, waited=outcome != "ok", latency_ms=latency,
                          eval_tokens=20, eval_ms=200.0, **kw)


def outcome(index, model, opponent, seat, result, wall, decisions, error=None):
    pm = PlannedMatch(index, model, "short", 1, opponent, seat)
    winner = {"win": seat, "loss": 1 - seat, "draw": None, "error": None}[result]
    ticks = None if result == "error" else 20
    return MatchOutcome(pm, winner, result, ticks, None if result == "error" else "max_ticks", wall, decisions,
                        error)


def make_result(status="completed"):
    cfg = BenchConfig(models=("m1", "m2"), game="battlecats", scenarios=("short",), seeds=(1,),
                      opponents=("preset:counter", "builtin:rush"), settings=LlmSettings(model="m1"),
                      max_ticks=20, max_matches=8, max_seconds=600.0)
    outs = [
        outcome(0, "m1", "preset:counter", 0, "win", 2.0, [rec(0, 100), rec(5, 300, "malformed", detail="壊れた")]),
        outcome(1, "m1", "preset:counter", 1, "loss", 4.0, [rec(0, 200)]),
        outcome(2, "m1", "builtin:rush", 0, "draw", 6.0, [rec(0, 400, "timeout")]),
        outcome(3, "m1", "builtin:rush", 1, "error", 50.0, [rec(0, 900)], error="RuntimeError: boom"),
        outcome(4, "m2", "preset:counter", 0, "win", 1.0, [rec(0, 50)]),
    ]
    return BenchResult(cfg, "0.99.0", 8, outs, status, "2026-10-17T09:00:00+09:00", "2026-10-17T09:08:07+09:00",
                       {"m1": {"wall_ms": 3000, "load_ms": 2500.0}, "m2": {"wall_ms": 100, "load_ms": None}})


class AggregateTests(unittest.TestCase):
    def setUp(self):
        self.result = make_result()
        self.summary = aggregate(self.result)

    def test_overall_counts_exclude_errors(self):
        s = self.summary["m1"]["all"]["all"]
        self.assertIsInstance(s, ModelSummary)
        self.assertEqual((s.games, s.wins, s.losses, s.draws, s.errors), (3, 1, 1, 1, 1))
        self.assertAlmostEqual(s.win_rate, 1 / 3)
        self.assertEqual(s.win_rate_ci, wilson(1, 3))
        self.assertAlmostEqual(s.score_rate, 1.5 / 3)
        self.assertEqual(s.score_rate_ci, wilson(1.5, 3))
        self.assertAlmostEqual(s.avg_match_s, 4.0)        # エラーの試合の 50 秒は含めない

    def test_decision_stats_match_summarize(self):
        s = self.summary["m1"]["all"]["all"]
        recs = [d for o in self.result.outcomes if o.planned.model == "m1" for d in o.decisions]
        self.assertEqual(s.decisions, summarize_decisions(recs))
        self.assertEqual(s.decisions.outcome_counts["malformed"], 1)

    def test_by_opponent_and_seat(self):
        m1 = self.summary["m1"]
        self.assertEqual(set(m1["opponent"]), {"preset:counter", "builtin:rush"})
        c = m1["opponent"]["preset:counter"]
        self.assertEqual((c.games, c.wins, c.losses, c.draws, c.errors), (2, 1, 1, 0, 0))
        r = m1["opponent"]["builtin:rush"]
        self.assertEqual((r.games, r.draws, r.errors), (1, 1, 1))
        self.assertEqual(set(m1["seat"]), {"0", "1"})
        s0, s1 = m1["seat"]["0"], m1["seat"]["1"]
        self.assertEqual((s0.games, s0.wins, s0.draws), (2, 1, 1))
        self.assertEqual((s1.games, s1.losses, s1.errors), (1, 1, 1))
        self.assertEqual(s1.win_rate_ci, wilson(0, 1))

    def test_every_model_present_even_without_games(self):
        result = make_result()
        result.outcomes = [o for o in result.outcomes if o.planned.model == "m1"]
        s = aggregate(result)["m2"]["all"]["all"]
        self.assertEqual(s.games, 0)
        self.assertEqual(s.win_rate, 0.0)
        self.assertEqual(s.win_rate_ci, wilson(0, 0))
        self.assertIsNone(s.avg_match_s)
        self.assertEqual(s.decisions.decisions, 0)


class PathTests(unittest.TestCase):
    def test_names_include_timestamp_and_avoid_existing(self):
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d)
            j, m, l = output_paths(out, NOW)
            self.assertEqual(j.name, "bench_20261017-090807.json")
            self.assertEqual(m.name, "bench_20261017-090807.md")
            self.assertEqual(l.name, "bench_20261017-090807_decisions.jsonl")
            m.write_text("x", encoding="utf-8")            # どれか1つでもあれば別名
            j2, m2, l2 = output_paths(out, NOW)
            self.assertEqual(j2.name, "bench_20261017-090807-2.json")
            self.assertEqual(l2.name, "bench_20261017-090807-2_decisions.jsonl")

    def test_write_report_never_overwrites_and_creates_folder(self):
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d) / "a" / "b"
            first = write_report(make_result(), out, NOW)
            self.assertTrue(all(p.is_file() for p in first))
            before = [p.read_bytes() for p in first]
            second = write_report(make_result("truncated"), out, NOW)
            self.assertEqual(len(set(first) | set(second)), 6)
            self.assertEqual([p.read_bytes() for p in first], before)
            self.assertIn("-2", second[0].name)


class ContentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.result = make_result()
        self.paths = write_report(self.result, pathlib.Path(self.tmp.name), NOW)

    def test_json_contents(self):
        data = json.loads(self.paths[0].read_text(encoding="utf-8"))
        self.assertEqual(data["format"], "llm-bench/1")
        self.assertEqual(data["status"], "completed")
        self.assertEqual(data["server_version"], "0.99.0")
        self.assertEqual(data["planned"], 8)
        cfg = data["config"]
        self.assertEqual(cfg["models"], ["m1", "m2"])
        self.assertEqual(cfg["game"], "battlecats")
        self.assertEqual(cfg["scenarios"], ["short"])
        self.assertEqual(cfg["seeds"], [1])
        self.assertEqual(cfg["opponents"], ["preset:counter", "builtin:rush"])
        self.assertEqual(cfg["max_ticks"], 20)
        self.assertEqual(cfg["max_matches"], 8)
        self.assertEqual(cfg["max_seconds"], 600.0)
        self.assertIs(cfg["settings"]["think"], False)
        self.assertEqual(cfg["settings"]["temperature"], 0.2)
        self.assertNotIn("model", cfg["settings"])          # モデルは models で示す
        self.assertEqual(data["warmup"]["m1"]["load_ms"], 2500.0)
        self.assertEqual(len(data["matches"]), 5)
        m3 = data["matches"][3]
        self.assertEqual((m3["index"], m3["model"], m3["opponent"], m3["llm_seat"]), (3, "m1", "builtin:rush", 1))
        self.assertEqual(m3["llm_result"], "error")
        self.assertEqual(m3["error"], "RuntimeError: boom")
        self.assertEqual(m3["decisions"], 1)
        self.assertNotIn("records", m3)
        self.assertEqual(data["matches"][0]["decision_stats"]["decisions"], 2)
        s = data["summary"]["m1"]["all"]["all"]
        self.assertEqual((s["games"], s["wins"], s["losses"], s["draws"], s["errors"]), (3, 1, 1, 1, 1))
        self.assertEqual(s["win_rate_ci"], list(wilson(1, 3)))
        self.assertEqual(s["decisions"]["decisions"], 5)
        self.assertEqual(data["summary"]["m1"]["seat"]["1"]["errors"], 1)
        self.assertIn("preset:counter", data["summary"]["m1"]["opponent"])

    def test_markdown_tables_and_notes(self):
        md = self.paths[1].read_text(encoding="utf-8")
        self.assertIn("完了", md)
        self.assertIn("m1", md)
        self.assertIn("1-1-1", md)
        lo, hi = wilson(1, 3)
        self.assertIn(f"{1 / 3:.1%}", md)
        self.assertIn(f"{lo:.1%}", md)
        self.assertIn(f"{hi:.1%}", md)
        self.assertIn("相手ごと", md)
        self.assertIn("陣営ごと", md)
        self.assertIn("preset:counter", md)
        self.assertIn("RuntimeError: boom", md)              # エラーの注記
        self.assertIn("0.99.0", md)

    def test_markdown_truncated_and_interrupted_notes(self):
        for status, word in (("truncated", "打ち切り"), ("interrupted", "中断")):
            r = make_result(status)
            md = render_markdown(r, aggregate(r))
            self.assertIn(word, md)
            self.assertIn("5", md)
            self.assertIn("8", md)

    def test_partial_when_a_model_failed_to_load(self):
        r = make_result()
        self.assertFalse(report_dict(r, aggregate(r))["partial"])
        self.assertEqual(report_dict(r, aggregate(r))["load_failures"], {})
        r.load_failures = {"m2": "モデル m2 は思考モードの指定に対応していない可能性があります"}
        data = report_dict(r, aggregate(r))
        self.assertTrue(data["partial"])
        self.assertEqual(data["load_failures"], r.load_failures)
        md = render_markdown(r, aggregate(r))
        self.assertIn("一部のみ", md)
        self.assertIn("読み込みに失敗", md)
        self.assertIn("m2", md)
        self.assertIn("思考モード", md)

    def test_jsonl_one_decision_per_line(self):
        lines = self.paths[2].read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 6)
        rows = [json.loads(x) for x in lines]
        self.assertEqual([r["match"] for r in rows], [0, 0, 1, 2, 3, 4])
        self.assertEqual(rows[-1]["model"], "m2")
        first = rows[1]
        for k in ("model", "scenario", "seed", "opponent", "llm_seat", "tick", "outcome", "latency_ms", "action"):
            self.assertIn(k, first)
        self.assertEqual(first["outcome"], "malformed")
        self.assertEqual(first["detail"], "壊れた")


if __name__ == "__main__":
    unittest.main()
