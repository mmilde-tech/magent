# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from config import PermissionMode
from core.tool_registry import ToolContext, execute_tool
from security.backups import BackupStore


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


if __name__ == "__main__":
    unittest.main()