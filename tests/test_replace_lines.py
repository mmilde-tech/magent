from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.security.backups import BackupStore
from magent.tools.filesystem import tool_replace_lines


class ReplaceLinesTests(unittest.TestCase):
    def test_replaces_range(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            backups = BackupStore(ws)
            p = ws / "x.py"
            p.write_text("line1\nline2\nline3\n", encoding="utf-8")
            r = tool_replace_lines(
                ws,
                "x.py",
                2,
                2,
                "replaced\n",
                PermissionMode.EDIT,
                backups,
            )
            self.assertTrue(r["success"])
            self.assertEqual(p.read_text(encoding="utf-8"), "line1\nreplaced\nline3\n")

    def test_rejects_inverted_range(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "x.py").write_text("a\n", encoding="utf-8")
            r = tool_replace_lines(ws, "x.py", 3, 1, "x", PermissionMode.EDIT, None)
            self.assertFalse(r["success"])
            self.assertIn("before start_line", r.get("error", ""))

    def test_rejects_start_past_eof(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "x.py").write_text("a\n", encoding="utf-8")
            r = tool_replace_lines(ws, "x.py", 5, 5, "x", PermissionMode.EDIT, None)
            self.assertFalse(r["success"])
            self.assertIn("past end", r.get("error", ""))


if __name__ == "__main__":
    unittest.main()