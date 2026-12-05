# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)

from __future__ import annotations

import unittest

from tools.runtime_assertions import _check_style_rules, _css_prop_js, tool_verify_runtime
from tools.runtime_verify_config import (
    _touch_matches,
    evaluate_runtime_verify_gate,
    runtime_verify_gate_nudge_message,
)


class TestStyleRules(unittest.TestCase):
    def test_contains_and_not_equals(self) -> None:
        fails = _check_style_rules(
            "linear-gradient(red, blue)",
            {"contains": "gradient", "not_equals": "none"},
            label="bg",
        )
        self.assertEqual(fails, [])

    def test_failure_messages(self) -> None:
        fails = _check_style_rules("none", {"contains": "gradient"}, label="bg")
        self.assertEqual(len(fails), 1)
        self.assertIn("gradient", fails[0])

    def test_css_prop_js(self) -> None:
        self.assertEqual(_css_prop_js("backgroundImage"), "background-image")
        self.assertEqual(_css_prop_js("background-image"), "background-image")


class TestRuntimeVerifyConfig(unittest.TestCase):
    def test_touch_matches(self) -> None:
        self.assertTrue(_touch_matches("*.js", {"app.js", "index.html"}))
        self.assertFalse(_touch_matches("*.css", {"app.js"}))
        self.assertTrue(
            _touch_matches("*.{js,html,htm,css,scss}", {"scripts.js", "index.html"})
        )
        self.assertFalse(
            _touch_matches("*.{js,html,htm,css,scss}", {"readme.md"})
        )

    def test_gate_no_yaml(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            out = evaluate_runtime_verify_gate(Path(td), {"a.js"})
            self.assertTrue(out["passed"])
            self.assertFalse(out["ran"])

    def test_nudge_includes_failures(self) -> None:
        msg = runtime_verify_gate_nudge_message({"failures": ["[s] Step 1: bad"]})
        self.assertIn("bad", msg)
        self.assertIn("verify_runtime", msg)


class TestToolVerifyRuntime(unittest.TestCase):
    def test_rejects_non_list_steps(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            out = tool_verify_runtime(Path(td), "index.html", {})
            self.assertFalse(out["success"])


if __name__ == "__main__":
    unittest.main()