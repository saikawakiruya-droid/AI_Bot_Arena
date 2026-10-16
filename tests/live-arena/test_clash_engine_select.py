"""live-arena のクラクラ型の本物のエンジンの選択(game-clash-classic の要件 17.2〜17.4、design.md LiveArenaEngineSelect)。

- 起動時に読み込むフォルダに game-clash があり、(クラクラ型, 本物)の試合オブジェクトが clash_engine.Match。
- エンジンを指定しない設定はモックのままで、既存の試合結果が変わらない。
- 本物を指定した試合は本物で進み、同期・全員エージェントで clash_engine.run_match と同じ結果。
- 選択肢の一覧(/api/options)にクラクラ型のエンジンと本物の方針(既定のボットを含む、既定の相手は balanced)が出る。
- 観戦画面の盤面・凡例に地形(#)と兵舎が出る。ダメージページが本物のイベント(ユニット同士・防衛塔から・建物へ)を
  攻撃者と対象の ID・建物の名前つきで表示する。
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
import clash_engine
import clash_mock
from agent_mock import AgentMock
from clash_bots import PRESETS
from live_arena import bootstrap
from live_arena.clock import FakeClock
from live_arena.config import ConfigError, parse_match_config
from live_arena.games import get_live_game, list_options
from live_arena.logbook import LogBook
from live_arena.session import ArenaSession

STATIC = helpers.LIVE_DIR / "live_arena" / "static"
NODE = shutil.which("node")


def doc(scenario="basic", policies=None, **extra):
    d = {"game": "clash", "scenario": scenario, "speed": "max", "mode": "sync"}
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


class BootstrapTest(unittest.TestCase):
    def test_game_clash_on_path(self):
        self.assertIn("game-clash", bootstrap.NODE_DIRS)
        root = bootstrap.add_paths()
        self.assertTrue((root / "game-clash" / "clash_engine").is_dir())


class GamesTest(unittest.TestCase):
    def test_get_live_game_real(self):
        from play_console.games import get_game
        real = get_live_game("clash", "real")
        self.assertIs(real.spec, get_game("clash", "real"))
        self.assertIs(real.spec.run_match, clash_engine.run_match)
        sc = real.spec.make_scenario("basic")
        self.assertIsInstance(real.match_factory(sc, True), clash_engine.Match)
        self.assertEqual(real.spec.catalog(sc), clash_engine.catalog(sc))
        mock = get_live_game("clash")
        self.assertIs(mock, get_live_game("clash", "mock"))
        self.assertIsInstance(mock.match_factory(mock.spec.make_scenario("basic"), True), clash_mock.Match)

    def test_options_list_clash_engines_and_presets(self):
        opts = list_options()
        cl = {g["name"]: g for g in opts["games"]}["clash"]
        self.assertEqual(cl["engines"], ["mock", "real"])
        self.assertEqual(cl["default_engine"], "mock")
        self.assertEqual(cl["policies"], cl["policies_by_engine"]["mock"])   # 従来の項目はモックのまま
        self.assertEqual(cl["policies_by_engine"]["mock"], ["script", "random", "wait"])
        real = cl["policies_by_engine"]["real"]
        for name in ("script", "random", "wait", *PRESETS):
            self.assertIn(name, real)
        self.assertEqual(cl["default_policy_by_engine"], {"mock": "script", "real": "balanced"})
        json.dumps(opts)


class ConfigTest(unittest.TestCase):
    def test_real_default_policy_is_balanced(self):
        cfg = parse_match_config(doc(engine="real"))
        self.assertEqual(cfg.engine, "real")
        self.assertEqual([s.agent.name for s in cfg.sides], ["balanced", "balanced"])
        self.assertEqual(parse_match_config(cfg.to_dict()), cfg)

    def test_default_is_mock(self):
        cfg = parse_match_config(doc())
        self.assertEqual(cfg.engine, "mock")
        self.assertEqual(cfg.sides[0].agent.name, "script")

    def test_presets_only_with_real(self):
        with self.assertRaises(ConfigError) as cm:
            parse_match_config(doc(policies=("rush", "wait")))
        self.assertIn("選べる値", str(cm.exception))
        cfg = parse_match_config(doc(engine="real", policies=("rush", "turtle")))
        self.assertEqual([s.agent.name for s in cfg.sides], ["rush", "turtle"])

    def test_unknown_engine_rejected(self):
        with self.assertRaises(ConfigError) as cm:
            parse_match_config(doc(engine="zzz"))
        self.assertIn("選べる値: mock, real", str(cm.exception))


class DeterminismTest(unittest.TestCase):
    def test_default_mock_unchanged(self):
        cfg = parse_match_config(doc(policies=("script", "random")))
        spec = get_live_game("clash").spec
        sc = spec.make_scenario("basic")
        expected = clash_mock.run_match([AgentMock(spec.make_policy(n, sc, p))
                                         for p, n in enumerate(("script", "random"))], sc)
        result, session = run_session(self, cfg)
        self.assertIsInstance(session.match, clash_mock.Match)
        same(self, result, expected)

    def test_real_equals_real_run_match(self):
        cases = [("basic", ("rush", "balanced")), ("short", ("eco", "turtle")),
                 ("wide", ("rule_sample", "script")), ("basic", ("random", "wait"))]
        for scenario, policies in cases:
            with self.subTest(scenario=scenario, policies=policies):
                cfg = parse_match_config(doc(scenario=scenario, policies=policies, engine="real"))
                spec = get_live_game("clash", "real").spec
                sc = spec.make_scenario(scenario)
                expected = clash_engine.run_match(
                    [AgentMock(spec.make_policy(n, sc, p)) for p, n in enumerate(policies)], sc)
                result, session = run_session(self, cfg)
                self.assertIsInstance(session.match, clash_engine.Match)
                same(self, result, expected)
                self.assertNotEqual(strip_cause(result.events), [])


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.h = ServerHarness(self)

    def test_start_real_snapshot_board_and_legend(self):
        status, body = self.h.post_json("/api/match", doc(engine="real", max_ticks=20, seed=1,
                                                          sides=[{"operator": "human"}, {"operator": "human"}]))
        self.assertEqual(status, 200, body)
        snap = self.h.get_json("/api/state")[1]
        self.assertEqual(snap["engine"], "real")
        self.assertEqual(snap["catalog"], clash_engine.catalog(
            get_live_game("clash", "real").spec.make_scenario("basic", 1, 20)))
        self.assertIn("#", "\n".join(snap["board"]))
        self.assertIn("#=地形", snap["legend"])
        self.assertIn("兵舎", snap["legend"])
        self.assertIn("大文字=先手 小文字=後手", snap["legend"])

    def test_start_default_mock_legend_unchanged(self):
        status, body = self.h.post_json("/api/match", doc(max_ticks=20,
                                                          sides=[{"operator": "human"}, {"operator": "human"}]))
        self.assertEqual(status, 200, body)
        snap = self.h.get_json("/api/state")[1]
        self.assertEqual(snap["engine"], "mock")
        self.assertNotIn("兵舎", snap["legend"])
        self.assertNotIn("地形", snap["legend"])


DAMAGE_JS = r"""
const DM = globalThis.DamageModel;
const m = DM.create();
m.game = "clash";
const ev = (seq, tick, e, dec) => ({seq, kind: "event", tick, player: e.player, text: "", decision_id: dec || null, data: {event: Object.assign({tick}, e)}});
DM.reset(m, 1);
const learned = DM.learn(m, {observations: [
  {my_buildings: [{id: 1, type: "town_hall"}], enemy_buildings: [{id: 2, type: "town_hall"}], my_units: [], enemy_units: []},
  {my_buildings: [{id: 2, type: "town_hall"}], enemy_buildings: [{id: 1, type: "town_hall"}], my_units: [], enemy_units: []}]});
const again = DM.learn(m, {observations: [{my_buildings: [{id: 1, type: "town_hall"}]}]});
DM.add(m, ev(1, 0, {event: "build", player: 0, building: "barracks", id: 3, x: 7, y: 6, level: 1, cause: {action_seq: 0, building_id: 3}}));
DM.add(m, ev(2, 0, {event: "build", player: 1, building: "tower", id: 6, x: 14, y: 6, level: 1, cause: {action_seq: 1, building_id: 6}}));
DM.add(m, ev(3, 15, {event: "deploy", player: 0, unit: "soldier", id: 7, x: 9, y: 6, cause: {action_seq: 2, unit_id: 7}}));
DM.add(m, ev(4, 15, {event: "deploy", player: 1, unit: "archer", id: 9, x: 12, y: 6, cause: {action_seq: 3, unit_id: 9}}));
const tower = DM.add(m, ev(5, 21, {event: "hit", player: 1, target_player: 0, damage: 11, target_id: 7, id: 6, attacker: "building", target: "unit", building: "tower", cause: {action_seq: 1, building_id: 6}}, "d-1"));
const uu = DM.add(m, ev(6, 27, {event: "hit", player: 0, target_player: 1, damage: 8, target_id: 9, id: 7, attacker: "unit", target: "unit", unit: "soldier", cause: {action_seq: 2, unit_id: 7}}, "d-2"));
const th = DM.add(m, ev(7, 31, {event: "hit", player: 0, target_player: 1, damage: 9, target_id: 2, id: 7, attacker: "unit", target: "building", unit: "soldier"}));
const brk = DM.add(m, ev(8, 40, {event: "hit", player: 1, target_player: 0, damage: 5, target_id: 3, id: 9, attacker: "unit", target: "building", unit: "archer", cause: {action_seq: 3, unit_id: 9}}, "d-3"));
const unknown = DM.add(m, ev(9, 41, {event: "hit", player: 1, target_player: 0, damage: 2, target_id: 99, id: 98, attacker: "building", target: "building", building: "tower"}));
const unknownUnit = DM.add(m, ev(10, 42, {event: "hit", player: 0, target_player: 1, damage: 1, target_id: 97, id: 96, attacker: "unit", target: "unit", unit: "archer"}));
console.log(JSON.stringify({
  learned, again,
  tower: [DM.unitText(m, tower), DM.targetText(m, tower), tower.decision_id],
  uu: [DM.unitText(m, uu), DM.targetText(m, uu), uu.decision_id],
  th: [DM.unitText(m, th), DM.targetText(m, th), th.decision_id],
  brk: [DM.unitText(m, brk), DM.targetText(m, brk)],
  unknown: [DM.unitText(m, unknown), DM.targetText(m, unknown)],
  unknownUnit: [DM.unitText(m, unknownUnit), DM.targetText(m, unknownUnit)],
  total: DM.totals(m, {side: "all", decision: "all"}).damage
}));
"""


@unittest.skipUnless(NODE, "node が無いのでダメージページの JS の確認を飛ばします")
class DamagePageClashRealTest(unittest.TestCase):
    def run_model(self, js):
        src = (STATIC / "damage.html").read_text(encoding="utf-8")
        model = [b for a, b in re.findall(r"<script([^>]*)>(.*?)</script>", src, flags=re.S) if 'id="damage-model"' in a]
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "t.js"
            path.write_text(model[0] + js, encoding="utf-8")
            res = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout.strip().splitlines()[-1])

    def test_real_clash_hits(self):
        out = self.run_model(DAMAGE_JS)
        self.assertTrue(out["learned"])
        self.assertFalse(out["again"])
        self.assertEqual(out["tower"], ["防衛塔(ID 6)", "兵士(ID 7)", "d-1"])
        self.assertEqual(out["uu"], ["兵士(ID 7)", "弓兵(ID 9)", "d-2"])
        self.assertEqual(out["th"], ["兵士(ID 7)", "タウンホール(ID 2)", None])
        self.assertEqual(out["brk"], ["弓兵(ID 9)", "兵舎(ID 3)"])
        self.assertEqual(out["unknown"], ["防衛塔(ID 98)", "建物(ID 99)"])
        self.assertEqual(out["unknownUnit"], ["弓兵(ID 96)", "ユニット(ID 97)"])
        self.assertEqual(out["total"], 36)

    def test_app_learns_names_from_snapshot(self):
        """画面は状態(観測)からも建物・ユニットの名前を覚え、表示済みの行の名前を書き直す。"""
        src = (STATIC / "damage.html").read_text(encoding="utf-8")
        app = [b for a, b in re.findall(r"<script([^>]*)>(.*?)</script>", src, flags=re.S) if 'id="damage-app"' in a][0]
        self.assertIn("DM.learn(model", app)


class ReadmeTest(unittest.TestCase):
    def test_readme_mentions_clash_engine(self):
        text = (helpers.LIVE_DIR / "README.md").read_text(encoding="utf-8")
        self.assertIn("クラクラ型", text)
        self.assertIn("balanced", text)


if __name__ == "__main__":
    unittest.main()
