# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.tools.builtin_web_smoke import builtin_web_smoke_nudge_message
from magent.tools.project_verify import VerifyGateReport
from magent.tools.web_coherence import (
    format_theme_background_unchanged_smoke_error,
    lint_css_theme_structure,
    lint_web_coherence,
    theme_css_issues_for_workspace,
)


class CssThemeStructureTests(unittest.TestCase):
    def test_duplicate_body_dark_mode_blocks(self) -> None:
        css = """
        body.dark-mode { --color-bg: #111; }
        body.dark-mode { --color-bg: #222; }
        """
        issues = lint_css_theme_structure(css, "css/styles.css")
        self.assertTrue(any("2 body.dark-mode" in i for i in issues))

    def test_inverted_gray900_with_color_bg_var(self) -> None:
        css = """
        body.dark-mode {
          --color-gray-900: #ffffff;
          --color-bg: var(--color-gray-900);
        }
        """
        issues = lint_css_theme_structure(css, "css/styles.css")
        self.assertTrue(any("light color" in i.lower() for i in issues))

    def test_lint_web_coherence_runs_theme_css_when_dark_mode_js(self) -> None:
        js = "document.body.classList.toggle('dark-mode');"
        css = "body.dark-mode { --color-gray-900: #fff; --color-bg: var(--color-gray-900); }"
        issues = lint_web_coherence(
            html_parts=[("index.html", '<button id="theme-toggle"></button>')],
            js_parts=[("js/scripts.js", js)],
            css_parts=[("css/styles.css", css)],
        )
        self.assertTrue(any("body.dark-mode" in i for i in issues))

    def test_theme_css_issues_for_workspace_reads_index_css(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "css").mkdir()
            (ws / "index.html").write_text(
                '<link rel="stylesheet" href="css/styles.css">',
                encoding="utf-8",
            )
            (ws / "css" / "styles.css").write_text(
                "body.dark-mode { }\nbody.dark-mode { --color-bg: #000; }\n",
                encoding="utf-8",
            )
            issues = theme_css_issues_for_workspace(ws)
            self.assertTrue(issues)

    def test_format_theme_background_unchanged_includes_hints(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "css").mkdir()
            (ws / "index.html").write_text(
                '<link href="css/a.css" rel="stylesheet">',
                encoding="utf-8",
            )
            (ws / "css" / "a.css").write_text(
                "body.dark-mode { --color-gray-900: #ffffff; --color-bg: var(--color-gray-900); }",
                encoding="utf-8",
            )
            msg = format_theme_background_unchanged_smoke_error(ws)
            self.assertIn("computed background", msg.lower())
            self.assertIn("hints:", msg.lower())

    def test_smoke_nudge_includes_theme_plan(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            report = VerifyGateReport(
                config_path=None,
                title="web smoke",
                passed=False,
                failures=[
                    {
                        "name": "index.html",
                        "error": "Theme toggle: computed background did not change",
                    }
                ],
            )
            nudge = builtin_web_smoke_nudge_message(report, workspace=ws)
            self.assertIn("read_file", nudge.lower())
            self.assertIn("theme smoke fix plan", nudge.lower())


if __name__ == "__main__":
    unittest.main()