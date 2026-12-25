from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.core.read_before_edit import read_before_edit_block_reason
from magent.core.tool_registry import ToolContext, execute_tool
from magent.security.backups import BackupStore


@unittest.skipUnless(shutil.which("node"), "node required for JS syntax check")
class EditSyntaxRevertTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.backups = BackupStore(self.ws)
        self.prev = config.EDIT_REVERT_ON_SYNTAX_REGRESSION
        config.EDIT_REVERT_ON_SYNTAX_REGRESSION = True

    def tearDown(self) -> None:
        config.EDIT_REVERT_ON_SYNTAX_REGRESSION = self.prev
        self.tmp.cleanup()

    def test_revert_breaking_edit(self) -> None:
        src = 'function a() { return 1; }\n'
        (self.ws / "x.js").write_text(src, encoding="utf-8")
        ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT, backups=self.backups)
        r = execute_tool(
            "edit_file",
            json.dumps(
                {
                    "path": "x.js",
                    "old_string": "function a() { return 1; }",
                    "new_string": "function a() { return 1",
                }
            ),
            ctx,
        )
        self.assertFalse(r["success"])
        self.assertTrue(r.get("reverted"))
        self.assertEqual((self.ws / "x.js").read_text(encoding="utf-8"), src)

    def test_after_excerpt_on_success(self) -> None:
        (self.ws / "y.js").write_text("const a = 1;\n", encoding="utf-8")
        ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT, backups=self.backups)
        r = execute_tool(
            "edit_file",
            json.dumps(
                {
                    "path": "y.js",
                    "old_string": "const a = 1;",
                    "new_string": "const a = 2;",
                }
            ),
            ctx,
        )
        self.assertTrue(r["success"])
        self.assertIn("after_excerpt", r)
        self.assertIn("new_total_lines", r)


class StaleGuardConsecutiveEditTests(unittest.TestCase):
    def test_edit_then_edit_without_reread(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            f = ws / "c.js"
            f.write_text("one\n", encoding="utf-8")
            digests: dict[str, str] = {}
            paths = {"c.js"}
            from magent.core.file_digest import record_path_read_digest, refresh_path_digest_after_write

            record_path_read_digest(digests, ws, "c.js")
            f.write_text("one\ntwo\n", encoding="utf-8")
            refresh_path_digest_after_write(digests, {}, ws, "c.js")
            err = read_before_edit_block_reason(
                ws,
                "c.js",
                paths,
                tool="edit_file",
                allow_create_without_read=True,
                path_digests=digests,
            )
            self.assertIsNone(err)


if __name__ == "__main__":
    unittest.main()