# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from security.workspace_guard import resolve_in_workspace


class WorkspaceGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_relative_path_inside(self) -> None:
        p = resolve_in_workspace(self.ws, "src/a.txt")
        self.assertTrue(str(p).startswith(str(self.ws.resolve())))

    def test_parent_escape_blocked(self) -> None:
        with self.assertRaises(PermissionError):
            resolve_in_workspace(self.ws, "../../etc/passwd")

    def test_symlink_escape_blocked(self) -> None:
        if os.name == "nt":
            self.skipTest("symlink jail test skipped on Windows without privilege")
        outside = Path(self.tmp.name).parent / "outside_magent_test.txt"
        outside.write_text("x", encoding="utf-8")
        link = self.ws / "link"
        link.symlink_to(outside)
        with self.assertRaises(PermissionError):
            resolve_in_workspace(self.ws, "link")


if __name__ == "__main__":
    unittest.main()