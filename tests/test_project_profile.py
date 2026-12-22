# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent.core.project_profile import (
    ProjectKind,
    delivery_requires_index_html,
    detect_project_profile,
    get_project_profile,
)
from magent.core.turn_integrity import delivery_gate_issues


class ProjectProfileTests(unittest.TestCase):
    def test_static_web_with_index(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            prof = detect_project_profile(ws)
            self.assertEqual(prof.kind, ProjectKind.STATIC_WEB)
            self.assertTrue(prof.static_http_smoke)

    def test_vite_without_root_index(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "vite.config.ts").write_text("export default {}", encoding="utf-8")
            (ws / "package.json").write_text(
                json.dumps({"devDependencies": {"vite": "5.0.0"}}),
                encoding="utf-8",
            )
            (ws / "src").mkdir()
            (ws / "src/App.tsx").write_text("export {}", encoding="utf-8")
            prof = detect_project_profile(ws)
            self.assertEqual(prof.kind, ProjectKind.NODE_APP)
            self.assertFalse(prof.static_http_smoke)
            self.assertFalse(prof.strict_index_delivery)

    def test_vite_css_only_page_task_no_index_delivery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "vite.config.ts").write_text("export default {}", encoding="utf-8")
            (ws / "package.json").write_text(
                json.dumps({"devDependencies": {"vite": "5.0.0"}}),
                encoding="utf-8",
            )
            (ws / "src").mkdir(parents=True)
            (ws / "src/index.css").write_text("body{}", encoding="utf-8")
            prompt = "add another card component styles to the page"
            self.assertFalse(
                delivery_requires_index_html(ws, requires_entry=True, user_text=prompt)
            )
            issues = delivery_gate_issues(
                user_text=prompt,
                assistant_text="Updated CSS.",
                touched_paths={"src/index.css"},
                workspace=ws,
                file_digests_before={},
            )
            self.assertFalse(any("index.html" in i for i in issues))

    def test_static_still_requires_index_on_page_task(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html><body></body></html>", encoding="utf-8")
            prompt = "add a fourth card to the page"
            self.assertTrue(
                delivery_requires_index_html(ws, requires_entry=True, user_text=prompt)
            )
            issues = delivery_gate_issues(
                user_text=prompt,
                assistant_text="Done.",
                touched_paths={"css/styles.css"},
                workspace=ws,
                file_digests_before={},
            )
            self.assertTrue(any("index.html was not edited" in i for i in issues))

    def test_folder_becomes_a_web_page_in_the_same_process(self) -> None:
        """Desktop stays open while mAgent builds the page; every browser gate depends on this."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            self.assertEqual(get_project_profile(ws).kind, ProjectKind.UNKNOWN)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            self.assertEqual(get_project_profile(ws).kind, ProjectKind.STATIC_WEB)
            self.assertTrue(get_project_profile(ws).static_http_smoke)


if __name__ == "__main__":
    unittest.main()