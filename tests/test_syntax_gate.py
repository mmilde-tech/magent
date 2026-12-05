# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.verification import (
    SyntaxGateReport,
    evaluate_syntax_gate,
    syntax_gate_nudge_message,
)


class SyntaxGateMissingFileTests(unittest.TestCase):
    def test_gate_flags_missing_linked_css(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(
                '<!DOCTYPE html><html><head>'
                '<link rel="stylesheet" href="CSS/styles.css">'
                "</head><body></body></html>",
                encoding="utf-8",
            )
            report = evaluate_syntax_gate(ws, {"index.html"}, strict_unknown=False)
            self.assertFalse(report.passed)
            missing = [f for f in report.failures if f.get("kind") == "missing_file"]
            self.assertTrue(any("CSS/styles.css" in f.get("path", "") for f in missing))
            lines = report.activity_lines()
            self.assertTrue(any("[MISSING FILE]" in ln for ln in lines))

    def test_nudge_surgical_when_only_missing_files(self) -> None:
        report = SyntaxGateReport(
            touched=["index.html", "CSS/styles.css"],
            failures=[
                {
                    "path": "CSS/styles.css",
                    "kind": "missing_file",
                    "error": "Missing on disk: CSS/styles.css.",
                }
            ],
            unknowns=[],
            passed=False,
        )
        msg = syntax_gate_nudge_message(report)
        self.assertIn("Surgical fix", msg)
        self.assertIn("write_file ONLY", msg)

    def test_nudge_retry_scope_when_syntax_error(self) -> None:
        report = SyntaxGateReport(
            touched=["index.html"],
            failures=[{"path": "index.html", "error": "Unclosed tag"}],
            unknowns=[],
            passed=False,
        )
        msg = syntax_gate_nudge_message(report)
        self.assertNotIn("Surgical fix", msg)
        self.assertIn("change only what failed", msg)


if __name__ == "__main__":
    unittest.main()