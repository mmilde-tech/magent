from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.core.turn_baseline import (
    TurnBaseline,
    capture_turn_baseline,
    filter_syntax_gate_with_baseline,
    split_syntax_failures,
)
from magent.tools.verification import SyntaxGateReport


class TurnBaselineTests(unittest.TestCase):
    def test_line_number_drift_is_preexisting(self) -> None:
        base = TurnBaseline(
            syntax_by_path={
                "a.js": {"valid": False, "errors": ["Line 4: Unexpected token"]},
            }
        )
        current = {"valid": False, "errors": ["Line 6: Unexpected token"]}
        new, pre = split_syntax_failures(base, current, "a.js")
        self.assertEqual(new, [])
        self.assertEqual(len(pre), 1)

    def test_split_new_vs_preexisting(self) -> None:
        base = TurnBaseline(
            syntax_by_path={
                "a.js": {"valid": False, "errors": ["old err"]},
            }
        )
        current = {"valid": False, "errors": ["old err", "new err"]}
        new, pre = split_syntax_failures(base, current, "a.js")
        self.assertEqual(new, ["new err"])
        self.assertEqual(pre, ["old err"])

    def test_filter_preexisting_only(self) -> None:
        base = TurnBaseline(
            syntax_by_path={
                "a.js": {"valid": False, "errors": ["old err"]},
            }
        )
        report = SyntaxGateReport(
            touched=["a.js"],
            failures=[
                {
                    "path": "a.js",
                    "errors": ["old err"],
                    "error": "old err",
                }
            ],
            unknowns=[],
            passed=False,
        )
        filtered, pre = filter_syntax_gate_with_baseline(report, base)
        self.assertTrue(filtered.passed)
        self.assertEqual(pre[0]["path"], "a.js")

    def test_smoke_filters_preexisting_js_error(self) -> None:
        from magent.core.turn_baseline import filter_web_smoke_failures

        base = TurnBaseline(
            page_js_probe_ok=True,
            page_js_errors=["ReferenceError: x is not defined"],
        )

        class _R:
            passed = False
            failures = [
                {"error": "JavaScript error on load: ReferenceError: x is not defined"}
            ]

        report = _R()
        filtered, pre = filter_web_smoke_failures(report, base)
        self.assertTrue(filtered.passed)
        self.assertEqual(len(pre), 1)

    def test_capture_disabled(self) -> None:
        from magent import config

        prev = config.GATE_BASELINE_ENABLED
        config.GATE_BASELINE_ENABLED = False
        try:
            with tempfile.TemporaryDirectory() as td:
                self.assertIsNone(capture_turn_baseline(Path(td), ["a.js"]))
        finally:
            config.GATE_BASELINE_ENABLED = prev


if __name__ == "__main__":
    unittest.main()