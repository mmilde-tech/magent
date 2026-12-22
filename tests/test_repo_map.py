from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent import config
from magent.core.repo_map import build_repo_map_text, score_files, collect_source_files
from magent.core.repo_map_turn import repo_map_turn_suffix
from magent.core.tool_registry import ToolContext, execute_tool
from magent.config import PermissionMode
from magent.security.backups import BackupStore


class RepoMapTests(unittest.TestCase):
    def test_finds_the_right_file_in_a_real_project(self) -> None:
        from magent.evals.repo_map.run import ranks

        missed = [task for task, rank in ranks() if not 0 < rank <= 5]
        self.assertLessEqual(len(missed), 2, missed)

    def test_large_page_does_not_outrank_the_module(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "docs.html").write_text(
                "<section>the session and the folder approval for a user</section>\n" * 300, encoding="utf-8"
            )
            (ws / "approval.go").write_text(
                "package x\n\ntype SessionApproval struct{}\n\nfunc ApproveFolder(session string) {}\n", encoding="utf-8"
            )
            text = build_repo_map_text(ws, user_text="folder approval is lost for the session")
            self.assertLess(text.index("approval.go"), (text + "docs.html").index("docs.html"))
            self.assertIn("ApproveFolder:5", text)

    def test_ranks_named_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "js").mkdir()
            (ws / "js" / "app.js").write_text(
                "function handleSlider() {}\nfunction init() {}\n", encoding="utf-8"
            )
            (ws / "other.js").write_text("function unrelated() {}\n", encoding="utf-8")
            files = collect_source_files(ws)
            scores = score_files(
                ws, files, user_text="fix handleSlider in js/app.js", query=None
            )
            self.assertGreater(scores.get("js/app.js", 0), scores.get("other.js", 0))
            text = build_repo_map_text(
                ws, user_text="handleSlider bug", max_files=5, max_chars=3000
            )
            self.assertIn("js/app.js", text)
            self.assertIn("handleSlider", text)

    def test_repo_map_tool(self) -> None:
        prev = config.REPO_MAP_ENABLED
        config.REPO_MAP_ENABLED = True
        try:
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                (ws / "a.css").write_text(".main { color: red; }\n", encoding="utf-8")
                ctx = ToolContext(workspace=ws, permission=PermissionMode.EDIT)
                r = execute_tool("repo_map", json.dumps({"query": "main color"}), ctx)
                self.assertTrue(r["success"])
                self.assertIn("a.css", r["map"])
        finally:
            config.REPO_MAP_ENABLED = prev

    def test_auto_suffix_on_fix_intent(self) -> None:
        prev = config.REPO_MAP_ENABLED
        prev_auto = config.REPO_MAP_AUTO_INJECT
        config.REPO_MAP_ENABLED = True
        config.REPO_MAP_AUTO_INJECT = True
        try:
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                (ws / "index.html").write_text('<div id="x"></div>', encoding="utf-8")
                suf = repo_map_turn_suffix(
                    ws, "fix the broken slider in index.html", ask_mode=False
                )
                self.assertIn("[mAgent repo_map]", suf)
                self.assertIn("index.html", suf)
        finally:
            config.REPO_MAP_ENABLED = prev
            config.REPO_MAP_AUTO_INJECT = prev_auto


if __name__ == "__main__":
    unittest.main()