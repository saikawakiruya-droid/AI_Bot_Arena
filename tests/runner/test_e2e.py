"""Docker の無い環境での一連の流れの検証(1.3, 1.4, 4.4, 9.3, 10.3, 11.1, 13.3, 13.4)。

- Docker の判定を「未導入」にした窓口(本番の DockerBackend + 偽のコマンド実行部品)で、AI生成スクリプトの
  評価が1試合も実行されずに日本語のエラーになる(実際の PC の Docker の有無に左右されない)
- 偽のコンテナ部品を差し込んだ窓口で、登録 → 評価 → 採用 → 改良版の登録 → 再評価が両ゲームで通る
- 組み込みボットだけの総当たりが Docker の状態にかかわらず成功する
"""
import json
import pathlib
import re
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fakes import AVAILABLE_STATUS, FakeCommandRunner, FakeContainerBackend, SourceResponder

from arena_runner import ArenaRunner
from arena_runner.errors import SandboxUnavailableError
from arena_runner.evaluator import DecisionRule
from arena_runner.sandbox.docker_backend import DockerBackend
from arena_runner.sandbox.protocol import DockerState, DockerStatus
from arena_runner.types import BotRef

RULE = DecisionRule(min_holdout_pairs=4)
IDLE_SRC = "def decide(obs):\n    return {'action': 'wait'}\n"
SOURCES = {
    "battlecats": ("class Bot:\n    def decide(self, obs):\n        if obs['money'] >= 50:\n"
                   "            return {'action': 'spawn', 'unit': 'swordsman'}\n        return {'action': 'wait'}\n"),
    "clash": ("def decide(obs):\n    w, h, p = obs['map']['width'], obs['map']['height'], obs['player']\n"
              "    if obs['trained'] > 0:\n        x = w // 2 if p == 0 else w // 2 - 1\n"
              "        return {'action': 'deploy', 'unit': 'soldier', 'x': x, 'y': h // 2}\n"
              "    if obs['money'] >= 30:\n        return {'action': 'train', 'unit': 'soldier'}\n"
              "    return {'action': 'wait'}\n"),
}
CONDITIONS = {
    "battlecats": {"dev": ["builtin:idle@1", "builtin:eco@1"], "holdout": ["builtin:idle@1"]},
    "clash": {"dev": ["builtin:idle@1", "builtin:turtle@1"], "holdout": ["builtin:idle@1"]},
}
STATES = [
    DockerStatus(DockerState.NOT_INSTALLED, None, "Docker が見つかりません。", "Docker Desktop を導入してください。"),
    DockerStatus(DockerState.DAEMON_DOWN, None, "Docker は導入済みですが動いていません。", "Docker Desktop を起動してください。"),
    DockerStatus(DockerState.IMAGE_MISSING, "24.0.7", "実行用イメージがありません。", "`docker pull python:3.12-slim`"),
    AVAILABLE_STATUS,
]


def write_conditions(path, game):
    c = CONDITIONS[game]
    path.write_text(json.dumps({
        "id": f"{game}-e2e", "game": game,
        "dev": {"opponents": c["dev"], "scenarios": ["basic"], "seeds": [1, 2]},
        "holdout": {"opponents": c["holdout"], "scenarios": ["basic"], "seeds": [9001, 9002]}}), encoding="utf-8")
    return path


class NoDockerTest(unittest.TestCase):
    def setUp(self):
        self.data = helpers.temp_dir(self)
        self.commands = FakeCommandRunner(which={})   # docker コマンドが無い PC
        self.runner = ArenaRunner(data_dir=self.data, backend=DockerBackend(runner=self.commands))
        self.addCleanup(self.runner.close)

    def test_status_is_not_installed_regardless_of_this_pc(self):
        status = self.runner.docker_status()
        self.assertIs(status.state, DockerState.NOT_INSTALLED)
        self.assertEqual(self.commands.calls, [])

    def test_script_evaluation_is_rejected_without_matches(self):
        v1 = self.runner.register_script("my_bot", IDLE_SRC)
        v2 = self.runner.register_script("my_bot", SOURCES["battlecats"], parent=1)
        cond = write_conditions(self.data / "cond.json", "battlecats")
        with self.assertRaises(SandboxUnavailableError) as cm:
            self.runner.evaluate("battlecats", v2, before=v1, conditions=cond, rule=RULE)
        text = str(cm.exception)
        self.assertIn("Docker", text)
        self.assertIn("1試合も始めません", text)
        self.assertIn("Docker Desktop", text)
        self.assertIs(cm.exception.status.state, DockerState.NOT_INSTALLED)
        conn = self.runner.store.conn
        for table in ("evaluations", "matches", "decisions"):
            self.assertEqual(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)
        self.assertFalse((self.data / "replays").exists())
        # docker run は一度も呼ばれない
        self.assertFalse(any(args[:2] == ["docker", "run"] for args, _ in self.commands.calls))

    def test_builtin_tournament_runs_without_docker(self):
        rep = self.runner.tournament("clash", [BotRef("builtin", "turtle", 1), BotRef("builtin", "raider", 1)],
                                     ["basic"], [1, 2])
        self.assertEqual(rep.matches, 4)
        self.assertEqual(rep.engine_errors, [])


class ImprovementLoopTest(unittest.TestCase):
    def test_register_evaluate_adopt_improve_reevaluate_in_both_games(self):
        for game in ("battlecats", "clash"):
            with self.subTest(game=game):
                data = helpers.temp_dir(self)
                backend = FakeContainerBackend(session_responder=lambda spec: SourceResponder())
                runner = ArenaRunner(data_dir=data, backend=backend)
                self.addCleanup(runner.close)
                cond = write_conditions(data / "cond.json", game)
                bot = f"{game}_bot"

                v1 = runner.register_script(bot, IDLE_SRC, note="待機だけ")
                v2 = runner.register_script(bot, SOURCES[game], parent=v1.version, note="攻める")
                first = runner.evaluate(game, v2, before=v1, conditions=cond, rule=RULE)
                self.assertEqual(first.verdict, "adopt", first.reasons_ja)
                self.assertEqual(runner.adopt(first.decision_id), v2)
                self.assertEqual(runner.adopted(bot), v2)

                v3 = runner.register_script(bot, SOURCES[game] + "# 改良版\n", parent=v2.version)
                second = runner.evaluate(game, v3, conditions=cond, rule=RULE)
                self.assertEqual((second.before, second.after), (v2, v3))
                self.assertIn(second.verdict, ("reject", "inconclusive"))   # 中身が同じなので改善しない
                self.assertTrue(second.reasons_ja)
                self.assertEqual(runner.adopted(bot), v2)

                hist = runner.history(bot)
                self.assertEqual([h.decision_id for h in hist], [first.decision_id, second.decision_id])
                self.assertTrue(hist[0].adopted)
                # 試合ごとに新しいコンテナを使い、すべて閉じた
                self.assertTrue(backend.sessions)
                self.assertTrue(all(s.closed for s in backend.sessions))
                self.assertEqual(len({s.spec.name for s in backend.sessions}), len(backend.sessions))

    def test_same_evaluation_is_reproducible(self):
        results = []
        for _ in range(2):
            data = helpers.temp_dir(self)
            backend = FakeContainerBackend(session_responder=lambda spec: SourceResponder())
            runner = ArenaRunner(data_dir=data, backend=backend)
            self.addCleanup(runner.close)
            v1 = runner.register_script("b", IDLE_SRC)
            v2 = runner.register_script("b", SOURCES["battlecats"])
            rep = runner.evaluate("battlecats", v2, before=v1,
                                  conditions=write_conditions(data / "c.json", "battlecats"), rule=RULE)
            results.append((rep.verdict, rep.reasons_ja, rep.dev_metrics, rep.holdout_metrics,
                            [(r.spec.index, r.winner, r.ticks, r.seats) for r in rep.dev_records]))
        self.assertEqual(results[0], results[1])


class BuiltinOnlyAnyDockerStateTest(unittest.TestCase):
    def test_builtin_tournament_succeeds_in_every_state(self):
        for status in STATES:
            with self.subTest(state=status.state):
                backend = FakeContainerBackend(status=status)
                runner = ArenaRunner(data_dir=helpers.temp_dir(self), backend=backend)
                self.addCleanup(runner.close)
                rep = runner.tournament("battlecats", [BotRef("builtin", "rush", 1), BotRef("builtin", "eco", 1)],
                                        ["basic"], [3])
                self.assertEqual(rep.matches, 2)
                self.assertEqual(backend.check_calls, 0)
                self.assertEqual(backend.started_specs, [])


class SuiteShapeTest(unittest.TestCase):
    def test_only_live_docker_tests_can_skip(self):
        """Docker の実地テスト以外は、どの PC でもスキップせずに実行される(13.4)。"""
        here = pathlib.Path(__file__).resolve().parent
        pattern = re.compile(r"skipUnless|skipIf|SkipTest|\.skipTest\(|unittest\.skip\b")
        offenders = [p.name for p in sorted(here.glob("test_*.py"))
                     if p.name not in ("test_docker_live.py", "test_e2e.py")
                     and pattern.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
