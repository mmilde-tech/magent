from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.edit_js_regression import maybe_revert_js_regression
from tools.web_console_probe import new_js_errors_since_baseline


class JsRegressionTests(unittest.TestCase):
    def test_new_errors_filter(self) -> None:
        base = ["TypeError: x"]
        cur = ["TypeError: x", "ReferenceError: y"]
        new = new_js_errors_since_baseline(base, cur)
        self.assertEqual(new, ["ReferenceError: y"])
        self.assertEqual(new_js_errors_since_baseline(base, base), [])

    def test_revert_on_new_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "app.js").write_text("ok", encoding="utf-8")
            result = maybe_revert_js_regression(
                ws,
                "app.js",
                {"success": True, "syntax_check": {"valid": True}},
                baseline_page_errors=[],
                backups=None,
                before_text="before",
                probe_cache={
                    "success": True,
                    "errors": ["ReferenceError: boom"],
                },
            )
            self.assertIn("warning", result)
            self.assertIn("new_since_baseline", result.get("js_probe", {}))


if __name__ == "__main__":
    unittest.main()