# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.read_before_edit import (
    auto_satisfy_read_before_edit,
    path_read_window,
    path_was_read,
    read_before_edit_block_reason,
    read_before_edit_gate_issues,
    record_path_read,
    record_path_read_window,
)


class ReadBeforeEditTests(unittest.TestCase):
    def test_block_edit_without_read(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "a.txt").write_text("hi", encoding="utf-8")
            read: set[str] = set()
            err = read_before_edit_block_reason(
                ws, "a.txt", read, tool="edit_file", allow_create_without_read=True
            )
            self.assertIsNotNone(err)

    def test_allow_write_new_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            err = read_before_edit_block_reason(
                ws, "new.txt", set(), tool="write_file", allow_create_without_read=True
            )
            self.assertIsNone(err)

    def test_edit_after_read_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "a.txt").write_text("hi", encoding="utf-8")
            read: set[str] = set()
            record_path_read(read, "a.txt")
            self.assertTrue(path_was_read("a.txt", read))
            err = read_before_edit_block_reason(
                ws, "a.txt", read, tool="edit_file", allow_create_without_read=True
            )
            self.assertIsNone(err)

    def test_read_window_per_path(self) -> None:
        wins: dict[str, tuple[int, int]] = {}
        record_path_read_window(wins, "styles.css", 480, 510)
        self.assertEqual(path_read_window(wins, "styles.css"), (480, 510))
        record_path_read_window(wins, "styles.css", 100, 120)
        self.assertEqual(path_read_window(wins, "styles.css"), (100, 120))

    def test_auto_satisfy_clears_missing_read_block(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "app.js").write_text("const x = 1;\n", encoding="utf-8")
            read: set[str] = set()
            digests: dict[str, str] = {}
            err = read_before_edit_block_reason(
                ws, "app.js", read, tool="edit_file", allow_create_without_read=True, path_digests=digests
            )
            self.assertIsNotNone(err)
            auto_satisfy_read_before_edit(ws, "app.js", read, digests)
            err2 = read_before_edit_block_reason(
                ws, "app.js", read, tool="edit_file", allow_create_without_read=True, path_digests=digests
            )
            self.assertIsNone(err2)

    def test_gate_catches_unread_touched(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<p>x</p>", encoding="utf-8")
            issues = read_before_edit_gate_issues(ws, {"index.html"}, set())
            self.assertEqual(len(issues), 1)


if __name__ == "__main__":
    unittest.main()