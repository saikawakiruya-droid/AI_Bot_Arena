"""ダメージの専用ページ(live-arena/live_arena/static/damage.html)の確認(design.md 追補2、12.1)。

- 1ファイルで完結し、外部の資源を読み込まない。メイン画面と同じ配信(/api/stream)を購読する。
- 表の列・絞り込み・合計の要素と日本語のラベルがある。名前は play-console と同じ。
- ページのモデル(node で動かす)が、ダメージだけを取り出し、陣営・由来の判断で絞り込め、合計が正しい。
"""
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

import helpers
from play_console import messages

PAGE = helpers.LIVE_DIR / "live_arena" / "static" / "damage.html"
MAIN = helpers.LIVE_DIR / "live_arena" / "static" / "index.html"
NODE = shutil.which("node")

REQUIRED_IDS = (
    "connection", "message", "back-link", "match-title", "tick",
    "total-0", "total-1", "total-count", "total-shown",
    "by-decision", "filter-side", "filter-decision", "filter-clear", "damage-table", "damage-rows", "damage-empty",
)
JA_LABELS = (
    "ダメージ", "観戦に戻る", "先手", "後手", "陣営", "由来の判断", "すべて", "行動に由来しない", "tick",
    "攻撃側", "攻撃したユニット", "対象", "残りHP", "基地", "合計", "絞り込みを解除", "由来の判断ごとの合計",
)


def text():
    return PAGE.read_text(encoding="utf-8")


def scripts(src):
    return re.findall(r"<script([^>]*)>(.*?)</script>", src, flags=re.S)


class DamagePageFileTest(unittest.TestCase):
    def test_no_external_resources(self):
        src = text()
        self.assertRegex(src, r"(?i)^<!doctype html>")
        self.assertIn('<html lang="ja"', src)
        self.assertIn('name="viewport"', src)
        self.assertNotRegex(src, r"https?://")
        self.assertNotRegex(src, r"(?i)<link\b|@import|@font-face|\bsrc\s*=|<(iframe|object|embed|img)\b")
        self.assertNotRegex(src, r"(?i)url\(")
        for attrs, body in scripts(src):
            self.assertNotIn("src", attrs)

    def test_subscribes_to_the_same_stream(self):
        src = text()
        self.assertIn('new EventSource("/api/stream")', src)
        for name in ("reset", "log", "state"):
            self.assertIn(f'addEventListener("{name}"', src)
        self.assertIn('"/api/state"', src)
        for m in re.finditer(r"(?:fetch|EventSource)\(\s*[\"'`]([^\"'`]*)", src):
            self.assertTrue(m.group(1).startswith("/api/"), m.group(1))

    def test_required_ids_and_labels(self):
        src = text()
        ids = re.findall(r'\bid="([^"]+)"', src)
        self.assertEqual(sorted({i for i in ids if ids.count(i) > 1}), [])
        self.assertEqual([i for i in REQUIRED_IDS if i not in ids], [])
        self.assertEqual([w for w in JA_LABELS if w not in src], [])
        self.assertRegex(src, r'<a[^>]*id="back-link"[^>]*href="/"')

    def test_same_look_as_main_page(self):
        """メイン画面(追補)と同じ色の決まりと見出しの形。"""
        src, main = text(), MAIN.read_text(encoding="utf-8")
        root = re.search(r":root\s*\{(.*?)\}", src, flags=re.S).group(1)
        main_root = re.search(r":root\s*\{(.*?)\}", main, flags=re.S).group(1)
        for name in ("--canvas", "--surface", "--pink", "--purple", "--purple-soft", "--world", "--danger"):
            value = re.search(re.escape(name) + r"\s*:\s*([^;]+);", main_root).group(1)
            self.assertRegex(root, re.escape(name) + r"\s*:\s*" + re.escape(value))
        self.assertIn("LIVE / DAMAGE LOG", src)
        self.assertIn('class="lamp"', src)
        self.assertIn('class="metric-card', src)

    def test_names_match_play_console(self):
        src = text()
        units = json.loads(re.search(r"var UNIT_NAMES = (\{.*?\});", src, flags=re.S).group(1))
        buildings = json.loads(re.search(r"var BUILDING_NAMES = (\{.*?\});", src, flags=re.S).group(1))
        self.assertEqual(units, messages.UNIT_NAMES)
        self.assertEqual(buildings, messages.BUILDING_NAMES)

    def test_damage_event_names_same_as_main_page(self):
        pick = lambda s: json.loads(re.search(r"var DAMAGE_EVENTS = (\{[^}]*\});", s).group(1))
        self.assertEqual(pick(text()), pick(MAIN.read_text(encoding="utf-8")))


MODEL_JS = r"""
const DM = globalThis.DamageModel;
const m = DM.create();
const out = {};
const E = (seq, kind, tick, player, did, data) => ({seq, kind, tick, player, text: kind + seq, decision_id: did, data});
const ev = (seq, tick, did, e) => E(seq, "event", tick, e.player, did, {event: Object.assign({tick}, e)});
DM.reset(m, 1);
DM.add(m, E(1, "decision", 0, 0, "t0p0", {decided_by: "human", exec_tick: 0}));
DM.add(m, ev(2, 0, "t0p0", {event: "spawn", player: 0, unit: "swordsman", id: 1, cause: {action_seq: 0, unit_id: 1}}));
out.r1 = DM.add(m, ev(3, 20, "t0p0", {event: "base_hit", player: 0, target_player: 1, damage: 10, hp: 990, cause: {action_seq: 0, unit_id: 1}}));
out.notDamage = DM.add(m, ev(4, 21, "t0p0", {event: "death", player: 0, unit: "swordsman"}));
DM.add(m, E(5, "decision", 5, 1, "t5p1", {decided_by: "agent", exec_tick: 5}));
DM.add(m, ev(6, 25, "t5p1", {event: "hit", player: 1, target_player: 0, unit: "archer", target: "swordsman", damage: 7, cause: {action_seq: 1, unit_id: 2}}));
DM.add(m, ev(7, 26, null, {event: "hit", player: 1, target_player: 0, damage: 3, target_id: 9, cause: {action_seq: null}}));
DM.add(m, ev(8, 30, "t0p0", {event: "base_hit", player: 0, target_player: 1, damage: 10, hp: 980, cause: {action_seq: 0, unit_id: 1}}));
out.dupe = DM.add(m, ev(8, 30, "t0p0", {event: "base_hit", player: 0, target_player: 1, damage: 10, hp: 980}));
out.all = DM.rows(m, {side: "all", decision: "all"}).map(r => r.seq);
out.side1 = DM.rows(m, {side: "1", decision: "all"}).map(r => r.seq);
out.dec = DM.rows(m, {side: "all", decision: "t0p0"}).map(r => r.seq);
out.none = DM.rows(m, {side: "all", decision: "none"}).map(r => r.seq);
out.totals = DM.totals(m, {side: "all", decision: "all"});
out.totalsSide0 = DM.totals(m, {side: "0", decision: "all"});
out.row = {unit: DM.unitText(m, out.r1), target: DM.targetText(m, out.r1), hp: out.r1.hp, decision: DM.decisionLabel(m, "t0p0")};
const r6 = DM.rows(m, {side: "1", decision: "t5p1"})[0];
out.row6 = {unit: DM.unitText(m, r6), target: DM.targetText(m, r6), decision: DM.decisionLabel(m, "t5p1")};
const r7 = DM.rows(m, {side: "all", decision: "none"})[0];
out.row7 = {unit: DM.unitText(m, r7), target: DM.targetText(m, r7), decision: DM.decisionLabel(m, null)};
out.unknownDecision = DM.decisionLabel(m, "t99p0");
out.query = [DM.parseQuery("?decision=t5p1"), DM.parseQuery(""), DM.parseQuery("?decision=none&x=1")];
DM.reset(m, 2);
out.afterReset = [DM.rows(m, {side: "all", decision: "all"}).length, DM.totals(m, {side: "all", decision: "all"}).count];
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node が無いのでダメージページの JS の確認を飛ばします")
class DamagePageScriptTest(unittest.TestCase):
    def run_node(self, source):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "t.js"
            path.write_text(source, encoding="utf-8")
            res = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_all_scripts_parse(self):
        for _, body in scripts(text()):
            with tempfile.TemporaryDirectory() as d:
                path = pathlib.Path(d) / "s.js"
                path.write_text(body, encoding="utf-8")
                res = subprocess.run([NODE, "--check", str(path)], capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_model_filters_and_totals(self):
        model = [b for a, b in scripts(text()) if 'id="damage-model"' in a]
        self.assertEqual(len(model), 1, '<script id="damage-model"> がありません')
        out = json.loads(self.run_node(model[0] + MODEL_JS).strip().splitlines()[-1])
        self.assertIsNone(out["notDamage"])
        self.assertIsNone(out["dupe"])
        self.assertEqual(out["all"], [3, 6, 7, 8])
        self.assertEqual(out["side1"], [6, 7])
        self.assertEqual(out["dec"], [3, 8])
        self.assertEqual(out["none"], [7])
        self.assertEqual(out["totals"]["count"], 4)
        self.assertEqual(out["totals"]["damage"], 30)
        self.assertEqual(out["totals"]["bySide"], [20, 10])
        self.assertEqual(out["totals"]["byDecision"], [
            {"id": "t0p0", "count": 2, "damage": 20, "lastTick": 30},
            {"id": "t5p1", "count": 1, "damage": 7, "lastTick": 25},
            {"id": None, "count": 1, "damage": 3, "lastTick": 26},
        ])
        self.assertEqual(out["totalsSide0"]["damage"], 20)
        self.assertEqual(out["totalsSide0"]["bySide"], [20, 10])  # 陣営ごとの合計は絞り込みに関係なく全体
        self.assertEqual(out["row"], {"unit": "剣士(ID 1)", "target": "基地", "hp": 990, "decision": "tick 0 先手(人間)"})
        self.assertEqual(out["row6"], {"unit": "弓兵(ID 2)", "target": "剣士", "decision": "tick 5 後手(エージェント)"})
        self.assertEqual(out["row7"], {"unit": "—", "target": "ID 9", "decision": "行動に由来しない"})
        self.assertEqual(out["unknownDecision"], "判断 t99p0")
        self.assertEqual(out["query"], [{"decision": "t5p1"}, {"decision": "all"}, {"decision": "none"}])
        self.assertEqual(out["afterReset"], [0, 0])


if __name__ == "__main__":
    unittest.main()
