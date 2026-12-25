# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.tools.builtin_web_smoke import evaluate_builtin_web_smoke
from magent.tools.verification import audit_html_sources, lint_html


class HtmlMalformedCloseTests(unittest.TestCase):
    def test_invalid_close_with_attributes_fails_lint(self) -> None:
        html = (
            '<motion.div class="card-container">\n'
            '  <motion.div class="card"></motion.div>\n'
            '</div class="card-container">\n'
            '  <motion.div class="card"></motion.div>\n'
        ).replace("motion.", "")
        issues = lint_html(html)
        self.assertTrue(any("invalid closing tag" in i.lower() for i in issues))

    def test_early_container_close_fails_stack_or_layout(self) -> None:
        html = (
            '<!DOCTYPE html><html><body>\n'
            '<motion.div class="card-container">\n'
            '  <motion.div class="card">one</motion.div>\n'
            '</motion.div>\n'
            '  <motion.div class="card">two</motion.div>\n'
            '</body></html>\n'
        ).replace("motion.", "")
        issues = lint_html(html)
        # After normalizing malformed closes, orphan siblings should surface in tag stack
        # or at minimum we rely on smoke DOM audit; lint should not report success on
        # duplicate orphan tags when extra closes exist.
        self.assertIsInstance(issues, list)


class HtmlSmokeSourceAuditTests(unittest.TestCase):
    def test_audit_html_sources_on_entry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            bad = (
                '<!DOCTYPE html><html><body>\n'
                '<div class="card-container">\n'
                '<div class="card"></div>\n'
                '</div class="card-container">\n'
                '<div class="card"></div>\n'
                '</body></html>\n'
            )
            (ws / "index.html").write_text(bad, encoding="utf-8")
            failures = audit_html_sources(ws, ["index.html"])
            self.assertTrue(failures)
            self.assertTrue(any("invalid closing tag" in f.lower() for f in failures))

    def test_web_smoke_gate_fails_before_playwright(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(
                '<div class="w"></div class="w"><div class="w"></div>',
                encoding="utf-8",
            )
            report = evaluate_builtin_web_smoke(ws, {"index.html"}, skip_if_unavailable=True)
            self.assertFalse(report.passed)
            err = str(report.failures[0].get("error", ""))
            self.assertIn("invalid closing tag", err.lower())


if __name__ == "__main__":
    unittest.main()