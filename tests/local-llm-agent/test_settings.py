"""2.1: 判断の設定(LlmSettings)の既定値と検証。"""
import dataclasses
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from llm_agent.settings import DEFAULT_BASE_URL, LlmConfigError, LlmSettings


class DefaultTests(unittest.TestCase):
    def test_defaults(self):
        s = LlmSettings(model="qwen3:4b")
        self.assertIs(s.think, False)
        self.assertEqual(s.temperature, 0.2)
        self.assertIsNone(s.max_tokens)
        self.assertEqual(s.timeout_s, 60.0)
        self.assertEqual(s.load_timeout_s, 300.0)
        self.assertEqual(s.recent_events, 8)
        self.assertEqual(s.num_ctx, 8192)
        self.assertEqual(s.keep_alive, "10m")
        self.assertIs(s.with_reason, False)
        self.assertEqual(s.base_url, DEFAULT_BASE_URL)
        self.assertEqual(DEFAULT_BASE_URL, "http://127.0.0.1:11434")

    def test_resolved_max_tokens(self):
        self.assertEqual(LlmSettings(model="m").resolved_max_tokens(), 256)
        self.assertEqual(LlmSettings(model="m", think=None).resolved_max_tokens(), 256)
        self.assertEqual(LlmSettings(model="m", think=True).resolved_max_tokens(), 2048)
        self.assertEqual(LlmSettings(model="m", think=True, max_tokens=100).resolved_max_tokens(), 100)
        self.assertEqual(LlmSettings(model="m", max_tokens=8192).resolved_max_tokens(), 8192)

    def test_frozen(self):
        s = LlmSettings(model="m")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            s.model = "x"

    def test_int_accepted_for_float_fields(self):
        s = LlmSettings(model="m", temperature=1, timeout_s=10)
        self.assertEqual(s.temperature, 1.0)
        self.assertEqual(s.timeout_s, 10.0)

    def test_localhost_accepted(self):
        for url in ("http://localhost:11434", "http://127.0.0.1:8080", "http://127.0.0.1"):
            self.assertEqual(LlmSettings(model="m", base_url=url).base_url, url)


class RangeTests(unittest.TestCase):
    """範囲の境界: 内側は通り、外側は項目名と範囲を含む日本語のエラー。"""

    CASES = [
        # (項目, 通る値, 拒む値, 範囲の文字列に含まれるべき語)
        ("temperature", [0.0, 2.0], [-0.01, 2.01], "2.0"),
        ("max_tokens", [1, 8192, None], [0, 8193], "8192"),
        ("timeout_s", [0.001, 600.0], [0, -1, 600.01], "600"),
        ("load_timeout_s", [0.001, 1800.0], [0, 1800.5], "1800"),
        ("recent_events", [0, 50], [-1, 51], "50"),
        ("num_ctx", [512, 131072], [511, 131073], "131072"),
    ]

    def test_boundaries(self):
        for field, ok_values, bad_values, word in self.CASES:
            for v in ok_values:
                with self.subTest(field=field, ok=v):
                    self.assertEqual(getattr(LlmSettings(model="m", **{field: v}), field), v)
            for v in bad_values:
                with self.subTest(field=field, bad=v):
                    with self.assertRaises(LlmConfigError) as cm:
                        LlmSettings(model="m", **{field: v})
                    msg = str(cm.exception)
                    self.assertIn(field, msg)
                    self.assertIn(word, msg)

    def test_config_error_is_value_error(self):
        self.assertTrue(issubclass(LlmConfigError, ValueError))


class TypeTests(unittest.TestCase):
    def assert_rejects(self, field, value):
        with self.assertRaises(LlmConfigError) as cm:
            LlmSettings(**{"model": "m", field: value})
        self.assertIn(field, str(cm.exception))
        return str(cm.exception)

    def test_bool_is_not_a_number(self):
        for field in ("temperature", "max_tokens", "timeout_s", "load_timeout_s", "recent_events", "num_ctx"):
            with self.subTest(field=field):
                self.assert_rejects(field, True)

    def test_wrong_types(self):
        cases = [
            ("temperature", "0.2"), ("max_tokens", 2.5), ("max_tokens", "256"), ("timeout_s", None),
            ("recent_events", 8.0), ("num_ctx", "8192"), ("think", 1), ("think", "true"),
            ("with_reason", 1), ("with_reason", None), ("keep_alive", 10), ("base_url", None),
            ("model", None), ("temperature", float("nan")), ("timeout_s", float("inf")),
        ]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                self.assert_rejects(field, value)

    def test_think_values(self):
        for v in (True, False, None):
            self.assertEqual(LlmSettings(model="m", think=v).think, v)

    def test_model_name(self):
        for bad in ("", "   ", "a" * 201):
            with self.subTest(bad=bad):
                msg = self.assert_rejects("model", bad)
                self.assertIn("200", msg)
        self.assertEqual(LlmSettings(model="a" * 200).model, "a" * 200)

    def test_keep_alive_empty(self):
        self.assert_rejects("keep_alive", "")

    def test_non_local_base_url(self):
        for url in ("http://example.com:11434", "http://192.168.1.10:11434", "https://127.0.0.1:11434",
                    "ftp://127.0.0.1", "127.0.0.1:11434", ""):
            with self.subTest(url=url):
                msg = self.assert_rejects("base_url", url)
                self.assertIn("127.0.0.1", msg)
                self.assertIn("localhost", msg)


class FromDictTests(unittest.TestCase):
    def test_from_dict(self):
        s = LlmSettings.from_dict({"model": "qwen3:4b", "think": True, "temperature": 0.5, "recent_events": 0})
        self.assertEqual(s, LlmSettings(model="qwen3:4b", think=True, temperature=0.5, recent_events=0))

    def test_from_dict_all_fields(self):
        d = {f.name: getattr(LlmSettings(model="m"), f.name) for f in dataclasses.fields(LlmSettings)}
        self.assertEqual(LlmSettings.from_dict(d), LlmSettings(model="m"))

    def test_unknown_keys(self):
        with self.assertRaises(LlmConfigError) as cm:
            LlmSettings.from_dict({"model": "m", "temprature": 0.1})
        msg = str(cm.exception)
        self.assertIn("temprature", msg)
        self.assertIn("temperature", msg)  # 使える項目の一覧

    def test_missing_model(self):
        with self.assertRaises(LlmConfigError) as cm:
            LlmSettings.from_dict({"think": True})
        self.assertIn("model", str(cm.exception))

    def test_not_a_dict(self):
        for bad in (None, [], "model"):
            with self.subTest(bad=bad):
                with self.assertRaises(LlmConfigError):
                    LlmSettings.from_dict(bad)

    def test_from_dict_validates(self):
        with self.assertRaises(LlmConfigError) as cm:
            LlmSettings.from_dict({"model": "m", "temperature": 3})
        self.assertIn("temperature", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
