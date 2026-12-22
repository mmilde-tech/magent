from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.tools.filesystem import tool_search_in_files


class SearchRegexTests(unittest.TestCase):
    def test_regex_finds_pattern(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "a.py").write_text("foo = 1\nbar = 2\n", encoding="utf-8")
            r = tool_search_in_files(ws, r"foo\s*=", regex=True, permission=PermissionMode.READ_ONLY)
            self.assertTrue(r["success"])
            self.assertEqual(len(r["matches"]), 1)

    def test_ignore_case_substring(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "a.txt").write_text("Hello WORLD\n", encoding="utf-8")
            r = tool_search_in_files(ws, "world", ignore_case=True, permission=PermissionMode.READ_ONLY)
            self.assertTrue(r["success"])
            self.assertEqual(r["matches"][0]["lines"][0]["line"], 1)


if __name__ == "__main__":
    unittest.main()