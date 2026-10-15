"""1ページの観戦・操作画面(live-arena/live_arena/static/index.html)の静的な確認。

- 1ファイルで完結し、外部の資源(http/https の参照・外部フォント・外部スクリプト)を読み込まない(10.5)。
- design.md の API のパス・配信(SSE)の種類名・操作のコマンド名を含む。
- 必須の要素(id)と日本語のラベルを含み、文言は live_arena.texts と同じ(10.4)。
- ログの「行動ごとの表示」の組み立て(8.1〜8.4)を、画面から取り出した JS を node で動かして確かめる
  (node が無い環境では飛ばす)。
"""
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

import helpers
from live_arena import texts

PAGE = helpers.LIVE_DIR / "live_arena" / "static" / "index.html"

API_PATHS = (
    "/api/options", "/api/state", "/api/stream", "/api/menu", "/api/match", "/api/control",
    "/api/operator", "/api/reserve", "/api/reserve/cancel", "/api/approval", "/api/note",
)
SSE_EVENTS = ("reset", "log", "state")
CONTROL_COMMANDS = ("pause", "resume", "step", "next_decision", "end", "speed", "mode")
APPROVAL_CHOICES = ("approve", "replace", "wait")
REQUIRED_IDS = (
    # 試合の準備
    "setup", "setup-form", "setup-game", "setup-scenario", "setup-seed", "setup-max-ticks",
    "setup-mode", "setup-speed", "setup-start",
    # 盤面・状態
    "board", "legend", "status", "status-lines", "run-state", "tick", "result", "saved",
    # 進行操作
    "controls", "btn-resume", "btn-pause", "btn-step", "btn-next-decision", "btn-end",
    "speed", "mode",
    # 陣営ごと
    "side-0", "side-1", "operator-0", "operator-1", "menu-0", "menu-1", "command-0", "command-1",
    "reserve-0", "reserve-1", "reservation-0", "reservation-1", "note-0", "note-1",
    "note-send-0", "note-send-1",
    # 承認パネル
    "approval-panel",
    # ログ
    "log", "log-view-timeline", "log-view-grouped", "log-timeline", "log-grouped",
    "filter-side", "filter-kind", "connection", "message",
)
JA_LABELS = (
    "試合の準備", "試合を開始", "ゲーム", "シナリオ", "乱数シード", "最大tick", "先手", "後手",
    "盤面", "凡例", "状態", "再開", "一時停止", "コマ送り", "次の判断点まで", "終了", "速さ", "判断モード",
    "操作者", "予約", "予約を取り消す", "指示メモ", "メモを送る", "承認待ち", "残り時間", "承認",
    "差し替え", "待機に変更", "ログ", "時系列", "行動ごと", "行動に由来しない出来事",
    "陣営なし", "判断", "イベント", "介入", "遅延・エラー", "保存先",
)


def page_text():
    return PAGE.read_text(encoding="utf-8")


def scripts(text):
    return re.findall(r"<script([^>]*)>(.*?)</script>", text, flags=re.S)


class PageFileTest(unittest.TestCase):
    def test_page_exists_as_single_file(self):
        self.assertTrue(PAGE.is_file(), f"{PAGE.name} がありません")
        static = PAGE.parent
        self.assertEqual(sorted(p.name for p in static.iterdir() if p.is_file()), ["index.html"])

    def test_no_external_resources(self):
        text = page_text()
        for m in re.finditer(r"https?://[^\s\"'`<>)]*", text):
            self.assertRegex(m.group(0), r"^http://(127\.0\.0\.1|localhost)(:|/|$)",
                             f"外部の参照があります: {m.group(0)}")
        self.assertNotRegex(text, r"(?i)<link\b", "<link> を使わず CSS は内包してください")
        self.assertNotRegex(text, r"(?i)@import", "@import は使いません")
        self.assertNotRegex(text, r"(?i)@font-face", "外部フォントは使いません")
        self.assertNotRegex(text, r"(?i)\bsrc\s*=", "src 属性で外部のファイルを読み込みません")
        self.assertNotRegex(text, r"(?i)url\(\s*['\"]?(?!data:)", "url() で外部の資源を読み込みません")
        self.assertNotRegex(text, r"(?i)<(iframe|object|embed|img)\b")
        self.assertNotIn("//cdn", text)

    def test_document_basics(self):
        text = page_text()
        self.assertRegex(text, r"(?i)^<!doctype html>")
        self.assertIn('<html lang="ja"', text)
        self.assertRegex(text, r'(?i)<meta charset="utf-8">')
        self.assertIn('name="viewport"', text)
        self.assertIn("prefers-color-scheme: dark", text)
        self.assertRegex(text, r"<title>[^<]*Live Arena[^<]*</title>")

    def test_api_paths_are_same_origin_literals(self):
        text = page_text()
        for path in API_PATHS:
            self.assertRegex(text, r"[\"'`]" + re.escape(path) + r"[\"'`?]", f"{path} がありません")
        self.assertIn('new EventSource("/api/stream")', text)
        for m in re.finditer(r"(?:fetch|EventSource)\(\s*[\"'`]([^\"'`]*)", text):
            self.assertTrue(m.group(1).startswith("/api/"), f"同一オリジンの相対パスではありません: {m.group(1)}")

    def test_sse_event_names(self):
        text = page_text()
        for name in SSE_EVENTS:
            self.assertIn(f'addEventListener("{name}"', text, f"SSE の {name} を受け取っていません")

    def test_commands_and_choices(self):
        text = page_text()
        for name in CONTROL_COMMANDS + APPROVAL_CHOICES:
            self.assertIn(f'"{name}"', text, f"コマンド {name} がありません")
        for key in ("player", "operator", "line", "choice", "text", "speed", "mode", "command"):
            self.assertIn(key, text)

    def test_required_ids(self):
        text = page_text()
        ids = re.findall(r'\bid="([^"]+)"', text)
        dup = sorted({i for i in ids if ids.count(i) > 1})
        self.assertEqual(dup, [], f"id が重複しています: {dup}")
        missing = [i for i in REQUIRED_IDS if i not in ids]
        self.assertEqual(missing, [], f"必須の要素がありません: {missing}")

    def test_japanese_labels(self):
        text = page_text()
        missing = [w for w in JA_LABELS if w not in text]
        self.assertEqual(missing, [], f"日本語のラベルがありません: {missing}")

    def test_wording_matches_texts_module(self):
        text = page_text()
        tables = (texts.DECIDED_BY_TEXT, texts.OPERATOR_TEXT, texts.MODE_TEXT, texts.RUN_STATE_TEXT)
        for table in tables:
            for key, label in table.items():
                self.assertIn(f'"{key}"', text, f"{key} の扱いがありません")
                self.assertIn(label, text, f"文言「{label}」が texts と一致しません")
        self.assertIn(texts.NO_CAUSE, text)

    def test_agent_log_types_have_labels(self):
        """判断の手続きが記録するエージェントのログの種類すべてに、画面の日本語ラベルがある。"""
        source = (helpers.LIVE_DIR / "live_arena" / "decisions.py").read_text(encoding="utf-8")
        emitted = set(re.findall(r'\{"type": "(\w+)"', source))
        self.assertIn("discarded_proposal", emitted)
        m = re.search(r"var AGENT_TYPE_TEXT = (\{[^}]*\});", page_text())
        self.assertIsNotNone(m, "AGENT_TYPE_TEXT がありません")
        labels = json.loads(m.group(1))
        self.assertEqual(sorted(emitted - set(labels)), [], "ラベルの無いエージェントのログの種類があります")

    def test_scripts_are_inline(self):
        found = scripts(page_text())
        self.assertTrue(found)
        for attrs, body in found:
            self.assertNotIn("src", attrs)
            self.assertTrue(body.strip())


NODE = shutil.which("node")

MODEL_TEST_JS = r"""
const LM = globalThis.LogModel;
const out = {};
const m = LM.create();
const E = (seq, kind, player, decision_id, extra) => Object.assign(
  {seq, kind, tick: seq, player, text: kind + seq, decision_id, data: {}}, extra || {});
// 判断の記録より先に、その判断の適用中のイベントが届く
LM.add(m, E(1, "system", null, null, {data: {type: "match_start"}}));
LM.add(m, E(2, "agent", 0, "t0p0", {data: {type: "request"}}));
LM.add(m, E(3, "event", 0, "t0p0", {data: {event: {event: "spawn"}}}));
out.pendingBeforeHeading = LM.groups(m).map(g => [g.id, g.decision ? g.decision.seq : null, g.children.map(c => c.seq)]);
LM.add(m, E(4, "decision", 0, "t0p0", {data: {decided_by: "approved", human_involved: true}}));
LM.add(m, E(5, "decision", 1, "t0p1", {data: {decided_by: "agent"}}));
LM.add(m, E(6, "event", null, null, {data: {event: {event: "income"}}}));
LM.add(m, E(7, "event", 1, "t0p0", {data: {event: {event: "hit"}}}));     // 後の tick の由来つきイベント
LM.add(m, E(8, "intervention", 0, null, {data: {type: "note", note_id: 1, text: "x"}}));
LM.add(m, E(7, "event", 1, "t0p0", {data: {event: {event: "hit"}}}));     // 再送(重複)は無視
LM.add(m, E(9, "agent", 1, "t0p1", {data: {type: "error"}}));
out.timeline = LM.timeline(m).map(e => e.seq);
out.groups = LM.groups(m).map(g => [g.id, g.decision ? g.decision.seq : null, g.children.map(c => c.seq)]);
out.unattributed = LM.unattributed(m).map(e => e.seq);
out.others = LM.others(m).map(e => e.seq);
out.lastId = m.lastSeq;
out.side0 = LM.timeline(m).filter(e => LM.matches(e, {side: "0", kinds: ["decision","event","intervention","agent","system"]})).map(e => e.seq);
out.sideNone = LM.timeline(m).filter(e => LM.matches(e, {side: "none", kinds: ["decision","event","intervention","agent","system"]})).map(e => e.seq);
out.kindAgent = LM.timeline(m).filter(e => LM.matches(e, {side: "all", kinds: ["agent"]})).map(e => e.seq);
out.decidedBy = LM.decidedByLabel(LM.timeline(m)[3]);
// reset の後は全件が送り直されるので、同じ試合番号でも毎回空にして組み直す
// (サーバーの再起動で試合番号が 1 から振り直された場合も、送り直された記録を取りこぼさない)
LM.reset(m, 1); out.afterFirstReset = LM.timeline(m).length;
LM.add(m, E(1, "system", null, null, {data: {type: "match_start"}}));
LM.add(m, E(2, "decision", 0, "t0p0", {data: {decided_by: "agent"}}));
LM.reset(m, 1); out.afterSameReset = [LM.timeline(m).length, LM.groups(m).length, m.lastSeq];
LM.add(m, E(1, "system", null, null, {data: {type: "match_start"}}));
LM.add(m, E(2, "event", 0, "t0p0", {data: {event: {event: "spawn"}}}));
out.rebuiltAfterSameReset = [LM.timeline(m).map(e => e.seq), LM.groups(m).map(g => [g.id, g.children.map(c => c.seq)])];
LM.reset(m, 2); out.afterNewMatch = [LM.timeline(m).length, LM.groups(m).length, LM.unattributed(m).length, m.lastSeq];
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node が無いので画面の JS の確認を飛ばします")
class PageScriptTest(unittest.TestCase):
    def run_node(self, source):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "t.js"
            path.write_text(source, encoding="utf-8")
            res = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_all_scripts_parse(self):
        for _, body in scripts(page_text()):
            with tempfile.TemporaryDirectory() as d:
                path = pathlib.Path(d) / "s.js"
                path.write_text(body, encoding="utf-8")
                res = subprocess.run([NODE, "--check", str(path)], capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_log_model_groups_by_action(self):
        model = [b for a, b in scripts(page_text()) if 'id="log-model"' in a]
        self.assertEqual(len(model), 1, '<script id="log-model"> がありません')
        out = json.loads(self.run_node(model[0] + MODEL_TEST_JS).strip().splitlines()[-1])
        # 見出しが届く前のイベント・エージェントの記録は、その判断のまとまりに入っている(見出しは未着)
        self.assertEqual(out["pendingBeforeHeading"], [["t0p0", None, [2, 3]]])
        self.assertEqual(out["timeline"], [1, 2, 3, 4, 5, 6, 7, 8, 9])
        # 見出しが届いた後も同じまとまり、後から届いた由来つきイベントは発生順に追記(8.2)
        self.assertEqual(out["groups"], [["t0p0", 4, [2, 3, 7]], ["t0p1", 5, [9]]])
        self.assertEqual(out["unattributed"], [6])  # 行動に由来しない出来事(8.3)
        self.assertEqual(out["others"], [1, 8])     # 介入・お知らせ
        self.assertEqual(out["lastId"], 9)
        # 陣営・種類の絞り込み(8.4)
        self.assertEqual(out["side0"], [2, 3, 4, 8])
        self.assertEqual(out["sideNone"], [1, 6])
        self.assertEqual(out["kindAgent"], [2, 9])
        self.assertEqual(out["decidedBy"], texts.DECIDED_BY_TEXT["approved"])
        self.assertEqual(out["afterFirstReset"], 0)
        self.assertEqual(out["afterSameReset"], [0, 0, 0])
        self.assertEqual(out["rebuiltAfterSameReset"], [[1, 2], [["t0p0", [2]]]])
        self.assertEqual(out["afterNewMatch"], [0, 0, 0, 0])


if __name__ == "__main__":
    unittest.main()
