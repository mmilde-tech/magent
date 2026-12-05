# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core.tool_registry import ToolContext, execute_tool
from security.backups import BackupStore
from config import PermissionMode
from tools.web_coherence import (
    find_missing_local_assets,
    lint_web_coherence,
    local_asset_hrefs,
)


class WebCoherenceTests(unittest.TestCase):
    def test_local_asset_hrefs_dedupes(self) -> None:
        html = (
            '<link href="css/a.css">'
            '<script src="js/b.js"></script>'
            '<link href="css/a.css">'
        )
        self.assertEqual(local_asset_hrefs(html), ["css/a.css", "js/b.js"])

    def test_lint_web_coherence_allows_distinct_script_src(self) -> None:
        html = (
            '<!DOCTYPE html><html><body>'
            '<script src="https://cdn.example/chart.js"></script>'
            '<script src="js/scripts.js"></script>'
            "</body></html>"
        )
        issues = lint_web_coherence(
            html_parts=[("index.html", html)],
            js_parts=[],
            css_parts=[],
        )
        self.assertFalse(any("duplicate <script" in i for i in issues))

    def test_lint_web_coherence_flags_duplicate_script_src(self) -> None:
        html = (
            '<!DOCTYPE html><html><body>'
            '<script src="js/app.js"></script>'
            '<script src="js/app.js"></script>'
            "</body></html>"
        )
        issues = lint_web_coherence(
            html_parts=[("index.html", html)],
            js_parts=[],
            css_parts=[],
        )
        self.assertTrue(any("duplicate <script" in i for i in issues))

    def test_find_missing_local_assets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(
                '<link rel="stylesheet" href="styles/main.css">',
                encoding="utf-8",
            )
            self.assertEqual(find_missing_local_assets(ws, ["index.html"]), ["styles/main.css"])

    def test_write_html_warns_missing_linked_assets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            ctx = ToolContext(
                workspace=ws,
                permission=PermissionMode.EDIT,
                backups=BackupStore(ws),
                ask_only=False,
            )
            args = json.dumps(
                {
                    "path": "index.html",
                    "content": (
                        '<!DOCTYPE html><html><head>'
                        '<link rel="stylesheet" href="app.css">'
                        "</head><body></body></html>"
                    ),
                }
            )
            result = execute_tool("write_file", args, ctx)
            self.assertTrue(result.get("success"))
            self.assertIn("app.css", result.get("linked_assets_missing", []))
            self.assertIn("not on disk", str(result.get("warning", "")))


if __name__ == "__main__":
    unittest.main()