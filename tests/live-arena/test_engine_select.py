"""live-arena のエンジンの選択(game-battlecats の要件 13.2〜13.5、design.md LiveArenaEngineSelect)。

- 試合の設定にエンジン名(省略時はモック)。エンジンを指定しない設定は従来どおりモックで結果が変わらない。
- 本物のエンジン(battlecats_engine)を指定した試合は本物で進み、同期・全員エージェントで本物の run_match と同じ結果。
- 無いエンジン名は日本語の理由と選べる値つきで拒否する(クラクラ型の real は game-clash-classic 5.2 から選べる)。
- 選択肢の一覧(/api/options)にゲームごとのエンジンとエンジンごとの方針(既定のボットを含む)が出る。
- 開始画面にエンジンの選択があり、ダメージページが本物のユニット同士の攻撃(攻撃者と対象の ID)を表示できる。
"""
import json
import pathlib
import queue
import re
import shutil
import subprocess
import tempfile
import unittest

import helpers
from helpers import ServerHarness, drive_session, strip_cause
import battlecats_engine
import battlecats_mock
from agent_mock import AgentMock
from battlecats_bots import PRESETS
from live_arena import games
from live_arena.clock import FakeClock
from live_arena.config import ConfigError, MatchConfig, parse_match_config
from live_arena.games import get_live_game, list_options
from live_arena.logbook import LogBook
from live_arena.session import ArenaSession

STATIC = helpers.LIVE_DIR / "live_arena" / "static"
NODE = shutil.which("node")


def doc(game="battlecats", scenario="basic", policies=None, **extra):
    d = {"game": game, "scenario": scenario, "speed": "max", "mode": "sync"}
    if policies is not None:
        d["sides"] = [{"agent": {"kind": "policy", "name": n}} for n in policies]
    d.update(extra)
    return d


def run_session(test, cfg):
    inbox = queue.Queue()
    s = ArenaSession(cfg, get_live_game(cfg.game, cfg.engine), FakeClock(), LogBook(), inbox.put)
    test.addCleanup(s.close)
    return drive_session(s, inbox), s


def same(test, a, b):
    test.assertEqual(strip_cause(a.events), strip_cause(b.events))
    test.assertEqual(a.states, b.states)
    test.assertEqual(a.summary, b.summary)
    test.assertEqual(a.actions, b.actions)


class ConfigEngineTest(unittest.TestCase):
    def test_default_is_mock(self):
        cfg = parse_match_config(doc())
        self.assertEqual(cfg.engine, "mock")
        self.assertEqual(cfg.to_dict()["engine"], "mock")
        self.assertEqual(parse_match_config(doc(engine=None)).engine, "mock")
        # 直接作った設定も既定はモック(後方互換)
        self.assertEqual(MatchConfig(game="battlecats", scenario="basic", seed=None, max_ticks=None,
                                     sides=cfg.sides).engine, "mock")

    def test_real_round_trip(self):
        cfg = parse_match_config(doc(engine="real", policies=("counter", "rush")))
        self.assertEqual(cfg.engine, "real")
        self.assertEqual([s.agent.name for s in cfg.sides], ["counter", "rush"])
        self.assertEqual(parse_match_config(cfg.to_dict()), cfg)

    def test_real_default_policy_is_counter(self):
        cfg = parse_match_config(doc(engine="real"))
        self.assertEqual([s.agent.name for s in cfg.sides], ["counter", "counter"])
        self.assertEqual(parse_match_config(doc()).sides[0].agent.name, "threshold")

    def test_presets_only_with_real(self):
        with self.assertRaises(ConfigError) as cm:
            parse_match_config(doc(policies=("counter", "wait")))
        self.assertIn("選べる値", str(cm.exception))

    def test_unknown_engine_rejected(self):
        with self.assertRaises(ConfigError) as cm:
            parse_match_config(doc(game="clash", engine="zzz"))
        msg = str(cm.exception)
        for w in ("エンジン", "zzz", "クラクラ型", "選べる値: mock, real"):
            self.assertIn(w, msg)
        self.assertEqual(parse_match_config(doc(game="clash", engine="real")).engine, "real")   # クラクラ型の本物は選べる
        with self.assertRaises(ConfigError) as cm:
            parse_match_config(doc(engine="zzz"))
        self.assertIn("選べる値: mock, real", str(cm.exception))
        with self.assertRaises(ConfigError):
            parse_match_config(doc(engine=3))

    def test_real_scenarios_checked(self):
        with self.assertRaises(ConfigError) as cm:
            parse_match_config(doc(engine="real", scenario="nope"))
        self.assertIn("選べる値", str(cm.exception))


class GamesTest(unittest.TestCase):
    def test_get_live_game(self):
        self.assertIs(get_live_game("battlecats"), get_live_game("battlecats", "mock"))
        real = get_live_game("battlecats", "real")
        self.assertIs(real.spec.run_match, battlecats_engine.run_match)
        sc = real.spec.make_scenario("basic")
        self.assertIsInstance(real.match_factory(sc, True), battlecats_engine.Match)
        self.assertIsInstance(get_live_game("battlecats").match_factory(
            get_live_game("battlecats").spec.make_scenario("basic"), True), battlecats_mock.Match)
        self.assertEqual(real.spec.catalog(sc), battlecats_engine.catalog(sc))

    def test_reuses_play_console_definition(self):
        """本物のゲーム定義・エンジンの一覧は play-console のものをそのまま使う(方針の一覧を二重に持たない)。"""
        from play_console.games import ENGINES as PC_ENGINES, get_game
        self.assertIs(get_live_game("battlecats", "real").spec, get_game("battlecats", "real"))
        self.assertIs(get_live_game("battlecats", "mock").spec, get_game("battlecats", "mock"))
        self.assertEqual(games.ENGINES, PC_ENGINES)

    def test_unknown_engine(self):
        with self.assertRaises(ValueError) as cm:
            get_live_game("clash", "zzz")
        self.assertIn("選べる値: mock, real", str(cm.exception))

    def test_options_list_engines_and_policies(self):
        opts = list_options()
        by = {g["name"]: g for g in opts["games"]}
        bc, cl = by["battlecats"], by["clash"]
        self.assertEqual(bc["engines"], ["mock", "real"])
        self.assertEqual(bc["default_engine"], "mock")
        self.assertEqual(cl["engines"], ["mock", "real"])   # クラクラ型の本物(game-clash-classic 5.2)
        self.assertEqual(bc["policies"], bc["policies_by_engine"]["mock"])     # 従来の項目はモックのまま
        real = bc["policies_by_engine"]["real"]
        for name in ("threshold", "random", "spawn", "wait", *PRESETS):
            self.assertIn(name, real)
        self.assertEqual(bc["default_policy_by_engine"], {"mock": "threshold", "real": "counter"})
        self.assertEqual(set(cl["policies_by_engine"]), {"mock", "real"})
        json.dumps(opts)


class DeterminismTest(unittest.TestCase):
    def test_default_mock_unchanged(self):
        cfg = parse_match_config(doc(policies=("threshold", "random")))
        spec = get_live_game("battlecats").spec
        sc = spec.make_scenario("basic")
        expected = battlecats_mock.run_match([AgentMock(spec.make_policy(n, sc, p))
                                              for p, n in enumerate(("threshold", "random"))], sc)
        result, _ = run_session(self, cfg)
        same(self, result, expected)

    def test_real_equals_real_run_match(self):
        cases = [("basic", ("counter", "rush")), ("decisive", ("tank", "eco")),
                 ("short", ("threshold", "rule_sample")), ("basic", ("random", "spawn"))]
        for scenario, policies in cases:
            with self.subTest(scenario=scenario, policies=policies):
                cfg = parse_match_config(doc(scenario=scenario, policies=policies, engine="real"))
                spec = get_live_game("battlecats", "real").spec
                sc = spec.make_scenario(scenario)
                expected = battlecats_engine.run_match(
                    [AgentMock(spec.make_policy(n, sc, p)) for p, n in enumerate(policies)], sc)
                result, session = run_session(self, cfg)
                self.assertIsInstance(session.match, battlecats_engine.Match)
                same(self, result, expected)
                self.assertNotEqual(strip_cause(result.events), [])


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.h = ServerHarness(self)

    def test_start_real_and_snapshot(self):
        status, body = self.h.post_json("/api/match", doc(engine="real", max_ticks=20, seed=1,
                                                          sides=[{"operator": "human"}, {"operator": "human"}]))
        self.assertEqual(status, 200, body)
        snap = self.h.get_json("/api/state")[1]
        self.assertEqual(snap["engine"], "real")
        self.assertEqual(snap["catalog"], battlecats_engine.catalog(
            get_live_game("battlecats", "real").spec.make_scenario("basic", 1, 20)))

    def test_start_default_snapshot_mock(self):
        status, body = self.h.post_json("/api/match", doc(max_ticks=20,
                                                          sides=[{"operator": "human"}, {"operator": "human"}]))
        self.assertEqual(status, 200, body)
        self.assertEqual(self.h.get_json("/api/state")[1]["engine"], "mock")

    def test_unknown_engine_400(self):
        status, body = self.h.post_json("/api/match", doc(game="clash", engine="zzz"))
        self.assertEqual(status, 400, body)
        self.assertIn("選べる値: mock, real", body["error"])

    def test_options(self):
        self.assertEqual(self.h.get_json("/api/options")[1], games.list_options())


class PageTest(unittest.TestCase):
    def test_setup_has_engine_selector(self):
        src = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertRegex(src, r'<select id="setup-engine"')
        self.assertIn("エンジン", src)
        for key in ("engines", "policies_by_engine", "default_policy_by_engine"):
            self.assertIn(key, src)
        self.assertIn("本物", src)


DAMAGE_JS = r"""
const DM = globalThis.DamageModel;
const m = DM.create();
m.game = "battlecats";
const ev = (seq, tick, e) => ({seq, kind: "event", tick, player: e.player, text: "", decision_id: null, data: {event: Object.assign({tick}, e)}});
DM.reset(m, 1);
DM.add(m, ev(1, 0, {event: "spawn", player: 0, unit: "archer", id: 3, cause: {action_seq: 0, unit_id: 3}}));
DM.add(m, ev(2, 0, {event: "spawn", player: 1, unit: "shield", id: 4, cause: {action_seq: 1, unit_id: 4}}));
const hit = DM.add(m, ev(3, 9, {event: "hit", player: 0, target_player: 1, unit: "archer", target: "shield", damage: 6, id: 3, target_id: 4, cause: {action_seq: 0, unit_id: 3}}));
const noCause = DM.add(m, ev(4, 9, {event: "hit", player: 1, target_player: 0, unit: "shield", target: "archer", damage: 2, id: 4, target_id: 3}));
const base = DM.add(m, ev(5, 9, {event: "base_hit", player: 0, target_player: 1, damage: 6, hp: 494, id: 3, cause: {action_seq: 0, unit_id: 3}}));
console.log(JSON.stringify({
  hit: [DM.unitText(m, hit), DM.targetText(m, hit)],
  noCause: [DM.unitText(m, noCause), DM.targetText(m, noCause)],
  base: [DM.unitText(m, base), DM.targetText(m, base)],
  total: DM.totals(m, {side: "all", decision: "all"}).damage
}));
"""


@unittest.skipUnless(NODE, "node が無いのでダメージページの JS の確認を飛ばします")
class DamagePageRealEventsTest(unittest.TestCase):
    def test_unit_vs_unit_hit_shows_ids(self):
        src = (STATIC / "damage.html").read_text(encoding="utf-8")
        model = [b for a, b in re.findall(r"<script([^>]*)>(.*?)</script>", src, flags=re.S) if 'id="damage-model"' in a]
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "t.js"
            path.write_text(model[0] + DAMAGE_JS, encoding="utf-8")
            res = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout.strip().splitlines()[-1])
        self.assertEqual(out["hit"], ["弓兵(ID 3)", "盾兵(ID 4)"])
        self.assertEqual(out["noCause"], ["盾兵(ID 4)", "弓兵(ID 3)"])
        self.assertEqual(out["base"], ["弓兵(ID 3)", "基地"])
        self.assertEqual(out["total"], 14)


if __name__ == "__main__":
    unittest.main()
