# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.security.backups import BackupStore
from magent.tools import filesystem as fs


class FilesystemToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.backups = BackupStore(self.ws)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_write_edit_crlf(self) -> None:
        fs.tool_write_file(self.ws, "a.txt", "line1\r\nline2", PermissionMode.EDIT, self.backups)
        r = fs.tool_edit_file(
            self.ws,
            "a.txt",
            "line1\n",
            "LINE1\n",
            PermissionMode.EDIT,
            False,
            self.backups,
        )
        self.assertTrue(r["success"])
        text = (self.ws / "a.txt").read_text(encoding="utf-8")
        self.assertIn("LINE1", text)

    def test_edit_not_found(self) -> None:
        fs.tool_write_file(self.ws, "b.txt", "hello", PermissionMode.EDIT, self.backups)
        r = fs.tool_edit_file(
            self.ws, "b.txt", "nope", "x", PermissionMode.EDIT, False, self.backups
        )
        self.assertFalse(r["success"])

    def test_edit_refuses_whole_file_rewrite(self) -> None:
        html = "<!DOCTYPE html>\n<html><body>old</body></html>\n"
        fs.tool_write_file(self.ws, "index.html", html, PermissionMode.EDIT, self.backups)
        new = "<!DOCTYPE html>\n<html><body>spinner css</body></html>\n"
        r = fs.tool_edit_file(
            self.ws,
            "index.html",
            html.replace("old", "MISSING"),
            new,
            PermissionMode.EDIT,
            False,
            self.backups,
        )
        self.assertFalse(r["success"])
        self.assertIn("write_file", r.get("error", ""))
        text = (self.ws / "index.html").read_text(encoding="utf-8")
        self.assertIn("old", text)

    def test_edit_requires_exact_whitespace_match(self) -> None:
        from magent import config

        fs.tool_write_file(
            self.ws, "a.css", ".x { color: red; }  \n", PermissionMode.EDIT, self.backups
        )
        prev = config.EDIT_FILE_RELAXED_MATCH
        config.EDIT_FILE_RELAXED_MATCH = False
        try:
            r = fs.tool_edit_file(
                self.ws,
                "a.css",
                ".x { color: red; }\n",
                ".x { color: blue; }\n",
                PermissionMode.EDIT,
                False,
                self.backups,
            )
        finally:
            config.EDIT_FILE_RELAXED_MATCH = prev
        self.assertFalse(r["success"])
        r2 = fs.tool_edit_file(
            self.ws,
            "a.css",
            ".x { color: red; }  ",
            ".x { color: blue; }  ",
            PermissionMode.EDIT,
            False,
            self.backups,
        )
        self.assertTrue(r2["success"], r2)
        self.assertIn("blue", (self.ws / "a.css").read_text(encoding="utf-8"))

    def test_read_file_line_range(self) -> None:
        fs.tool_write_file(
            self.ws,
            "lines.txt",
            "a\nb\nc\nd\n",
            PermissionMode.EDIT,
            self.backups,
        )
        r = fs.tool_read_file(
            self.ws, "lines.txt", PermissionMode.EDIT, start_line=2, end_line=3, line_numbers=True
        )
        self.assertTrue(r["success"])
        self.assertIn("2: b", r["content"])
        self.assertIn("3: c", r["content"])
        self.assertEqual(r["total_lines"], 4)

    def test_create_dir_and_move(self) -> None:
        fs.tool_write_file(self.ws, "x.txt", "data", PermissionMode.EDIT, self.backups)
        fs.tool_create_directory(self.ws, "sub", PermissionMode.EDIT)
        m = fs.tool_move_file(self.ws, "x.txt", "sub/x.txt", PermissionMode.EDIT, self.backups)
        self.assertTrue(m["success"])
        self.assertTrue((self.ws / "sub" / "x.txt").is_file())


if __name__ == "__main__":
    unittest.main()