# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.core.tool_registry import ToolContext, execute_tool
from magent.security.backups import BackupStore


class EditFileBatchRollbackTests(unittest.TestCase):
    def test_batch_rolls_back_on_second_edit_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            path = ws / "x.txt"
            path.write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
            backups = BackupStore(ws)
            ctx = ToolContext(workspace=ws, permission=PermissionMode.EDIT, backups=backups)
            args = {
                "path": "x.txt",
                "edits": [
                    {"old_string": "alpha", "new_string": "ALPHA"},
                    {"old_string": "missing", "new_string": "NOPE"},
                ],
            }
            result = execute_tool("edit_file", json.dumps(args), ctx)
            self.assertFalse(result.get("success"))
            self.assertTrue(result.get("batch_rolled_back"))
            self.assertEqual(path.read_text(encoding="utf-8"), "alpha\nbeta\ngamma\n")

    def test_batch_rolls_back_on_syntax_regression(self) -> None:
        original = (
            "<!DOCTYPE html><html><body><main><p>ok</p></main></body></html>\n"
        )
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            path = ws / "index.html"
            path.write_text(original, encoding="utf-8")
            backups = BackupStore(ws)
            ctx = ToolContext(workspace=ws, permission=PermissionMode.EDIT, backups=backups)
            args = {
                "path": "index.html",
                "edits": [
                    {"old_string": "<main>", "new_string": "<main><section>"},
                    {"old_string": "</main>", "new_string": "</main>"},
                ],
            }
            result = execute_tool("edit_file", json.dumps(args), ctx)
            self.assertFalse(result.get("success"))
            self.assertTrue(result.get("reverted") or result.get("batch_rolled_back"))
            self.assertEqual(path.read_text(encoding="utf-8"), original)


class EditFileBatchAnchoredTests(unittest.TestCase):
    def _run(self, original: str, edits: list[dict]) -> tuple[dict, str]:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            path = ws / "x.txt"
            path.write_text(original, encoding="utf-8")
            ctx = ToolContext(workspace=ws, permission=PermissionMode.EDIT, backups=BackupStore(ws))
            args = {"path": "x.txt", "edits": edits}
            result = execute_tool("edit_file", json.dumps(args), ctx)
            return result, path.read_text(encoding="utf-8")

    def test_moving_a_line_between_blocks_applies_against_original(self) -> None:
        # edits[0] inserts the line that edits[1] removes elsewhere: sequential apply
        # sees it twice, but each old_string was unique in the file the model read.
        original = "function sync() {\n  a();\n}\n\nfunction loop() {\n  b();\n  label();\n}\n"
        result, text = self._run(
            original,
            [
                {"old_string": "  a();\n}", "new_string": "  a();\n  label();\n}"},
                {"old_string": "  label();\n", "new_string": ""},
            ],
        )
        self.assertTrue(result.get("success"), result)
        self.assertEqual(result.get("batch_mode"), "anchored_to_original")
        self.assertEqual(
            text, "function sync() {\n  a();\n  label();\n}\n\nfunction loop() {\n  b();\n}\n"
        )

    def test_short_old_string_gets_original_context_prefix(self) -> None:
        original = "one\nx = 1\ntwo\n"
        result, text = self._run(
            original,
            [
                {"old_string": "one\n", "new_string": "one\nx = 1\n"},
                {"old_string": "x = 1\n", "new_string": "x = 2\n"},
            ],
        )
        self.assertTrue(result.get("success"), result)
        self.assertEqual(text, "one\nx = 1\nx = 2\ntwo\n")

    def test_truly_ambiguous_old_string_still_fails_with_lines(self) -> None:
        original = "top\nx = 1\nx = 1\n"
        result, text = self._run(
            original,
            [
                {"old_string": "top", "new_string": "TOP"},
                {"old_string": "x = 1", "new_string": "z"},
            ],
        )
        self.assertFalse(result.get("success"))
        self.assertTrue(result.get("batch_rolled_back"))
        self.assertIn("edits[1]", result.get("error", ""))
        self.assertEqual(text, original)

    def test_single_edit_ambiguity_reports_match_lines(self) -> None:
        result, _ = self._run("a\nfoo\nb\nfoo\n", [{"old_string": "foo", "new_string": "bar"}])
        self.assertFalse(result.get("success"))
        self.assertEqual(result.get("match_lines"), [2, 4])


class EditFailureLadderAmbiguityTests(unittest.TestCase):
    def test_ambiguous_hint_names_edit_and_lines(self) -> None:
        from magent.core.edit_failure_ladder import ladder_nudge

        hint = ladder_nudge(
            path="app.js",
            tool_name="edit_file",
            attempt=2,
            error="old_string matches 2 places",
            has_excerpt=False,
            result={"ambiguous": True, "match_lines": [120, 300], "batch_failed_at": 6},
        )
        self.assertIn("edits[6]", hint)
        self.assertIn("120, 300", hint)
        self.assertNotIn("not what the file holds", hint)


if __name__ == "__main__":
    unittest.main()