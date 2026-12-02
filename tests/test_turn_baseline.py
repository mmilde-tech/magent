from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.turn_baseline import (
    TurnBaseline,
    capture_turn_baseline,
    filter_syntax_gate_with_baseline,
    split_syntax_failures,
)
from tools.verification import SyntaxGateReport


class TurnBaselineTests(unittest.TestCase):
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

    def test_capture_disabled(self) -> None:
        import config

        prev = config.GATE_BASELINE_ENABLED
        config.GATE_BASELINE_ENABLED = False
        try:
            with tempfile.TemporaryDirectory() as td:
                self.assertIsNone(capture_turn_baseline(Path(td), ["a.js"]))
        finally:
            config.GATE_BASELINE_ENABLED = prev


if __name__ == "__main__":
    unittest.main()