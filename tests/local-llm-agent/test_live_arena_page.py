"""6.2: live-arena の画面の種類「ローカルLLM(Ollama)」とモデル名の欄(既存のページのテストと同じく文字列で確かめる)。"""
import http.client
import re
import tempfile
import unittest

import helpers  # noqa: F401  (sys.path の設定)

import live_arena  # noqa: F401

PAGE = helpers.LIVE_DIR / "live_arena" / "static" / "index.html"
OPTION = '<option value="ollama">ローカルLLM(Ollama)</option>'


def page_text():
    return PAGE.read_text(encoding="utf-8")


def function_body(text, name):
    """function name(...) { ... } の本体(中括弧の対応で切り出す)。"""
    m = re.search(r"function " + name + r"\([^)]*\)\s*\{", text)
    assert m, name
    depth, i = 1, m.end()
    while depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return text[m.end():i - 1]


class PageTextTests(unittest.TestCase):
    def test_kind_selectors_have_all_three_kinds(self):
        text = page_text()
        for p in (0, 1):
            m = re.search(r'<select id="setup-agent-kind-%d">(.*?)</select>' % p, text, flags=re.S)
            self.assertIsNotNone(m, p)
            options = m.group(1)
            self.assertIn('<option value="policy">方針(内蔵)</option>', options)
            self.assertIn('<option value="http">外部のエージェント(URL)</option>', options)
            self.assertIn(OPTION, options)

    def test_model_fields(self):
        text = page_text()
        for p in (0, 1):
            m = re.search(r'<label class="field" hidden><span>([^<]*)</span><input id="setup-model-%d"([^>]*)>' % p, text)
            self.assertIsNotNone(m, f"setup-model-{p} の欄(既定で隠す)がありません")
            self.assertIn("モデル名", m.group(1))
            self.assertIn('placeholder="qwen3.5:4b"', m.group(2))
            self.assertIn('type="text"', m.group(2))

    def test_toggle_shows_fields_by_kind(self):
        body = function_body(page_text(), "toggleAgentKind")
        self.assertIn('"ollama"', body)
        for field in ("setup-policy-", "setup-url-", "setup-model-"):
            self.assertIn(f'$("{field}" + p).parentNode.hidden', body)

    def test_build_config_sends_model_for_ollama(self):
        body = function_body(page_text(), "buildConfig")
        self.assertRegex(body, r'kind === "ollama"\)[^;]*agent\.model = \$\("setup-model-" \+ p\)\.value\.trim\(\)')
        self.assertIn('if (kind === "http") agent.url = $("setup-url-" + p).value.trim();', body)
        self.assertIn('agent.name = $("setup-policy-" + p).value', body)

    def test_ollama_default_timeout_is_60(self):
        text = page_text()
        self.assertIn('kind === "ollama" ? 60 : 10', function_body(text, "buildConfig"))


class ServedPageTests(unittest.TestCase):
    def test_served_page_has_kind_and_model_field(self):
        from live_arena.clock import FakeClock
        from live_arena.server import create_server
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        server = create_server(tmp.name, port=0, clock=FakeClock(), now_label=lambda: "test")
        server.start()
        self.addCleanup(server.close)
        conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
        try:
            conn.request("GET", "/", headers={"Host": f"127.0.0.1:{server.port}"})
            resp = conn.getresponse()
            body = resp.read().decode("utf-8")
        finally:
            conn.close()
        self.assertEqual(resp.status, 200)
        self.assertEqual(body.count(OPTION), 2)
        self.assertIn('id="setup-model-0"', body)
        self.assertIn('id="setup-model-1"', body)


if __name__ == "__main__":
    unittest.main()
