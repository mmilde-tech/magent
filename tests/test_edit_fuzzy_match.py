from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.core.edit_fuzzy_match import (
    edit_mismatch_feedback,
    find_closest_blocks,
    try_fuzzy_auto_replace,
)
from magent.core.tool_registry import ToolContext, execute_tool
from magent.security.backups import BackupStore


class EditFuzzyMatchTests(unittest.TestCase):
    def test_closest_block(self) -> None:
        file_text = "alpha\nbeta line\ngamma\n"
        old = "beta wrong\n"
        matches = find_closest_blocks(file_text, old)
        self.assertTrue(matches)
        self.assertEqual(matches[0].start_line, 2)

    def test_mismatch_feedback_has_excerpt(self) -> None:
        file_text = "const a = 1;\nconst b = 2;\n"
        fb = edit_mismatch_feedback(file_text, "const a = 9;")
        self.assertIn("closest_excerpt", fb)
        self.assertIn("copy_this_old_string", fb)
        self.assertIn("const a = 1;", fb["copy_this_old_string"])

    def test_fuzzy_auto_js(self) -> None:
        file_text = "const a = 1;\n"
        got = try_fuzzy_auto_replace(file_text, "const a = 1;", "const a = 2;", path="a.js")
        self.assertIsNotNone(got)
        updated, m = got
        assert updated is not None
        self.assertIn("const a = 2", updated)
        self.assertGreaterEqual(m.score, 0.9)


class EditFuzzyAutoToolTests(unittest.TestCase):
    def test_execute_fuzzy_auto(self) -> None:
        prev = config.EDIT_FUZZY_AUTO
        config.EDIT_FUZZY_AUTO = True
        try:
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                (ws / "z.js").write_text("const v = 10;\n", encoding="utf-8")
                ctx = ToolContext(
                    workspace=ws, permission=PermissionMode.EDIT, backups=BackupStore(ws)
                )
                r = execute_tool(
                    "edit_file",
                    json.dumps(
                        {
                            "path": "z.js",
                    "old_string": "const  v = 10;",
                    "new_string": "const v = 11;",
                        }
                    ),
                    ctx,
                )
                self.assertTrue(r["success"])
        finally:
            config.EDIT_FUZZY_AUTO = prev


if __name__ == "__main__":
    unittest.main()