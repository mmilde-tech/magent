# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.tools.git import _paths_from_porcelain_z, tool_git_commit


class GitCommitTests(unittest.TestCase):
    def test_porcelain_z_quoted_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            subprocess.run(["git", "init"], cwd=ws, capture_output=True, check=True)
            subprocess.run(
                ["git", "config", "user.email", "t@example.com"],
                cwd=ws,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "t"],
                cwd=ws,
                check=True,
            )
            spaced = ws / "my file.txt"
            spaced.write_text("x", encoding="utf-8")
            subprocess.run(["git", "add", "--", str(spaced)], cwd=ws, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=ws, check=True)
            spaced.write_text("y", encoding="utf-8")
            st = subprocess.run(
                ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                cwd=ws,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            parsed = _paths_from_porcelain_z(st.stdout or "")
            self.assertEqual(parsed, ["my file.txt"])

    def test_porcelain_z_rename_includes_both_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            subprocess.run(["git", "init"], cwd=ws, capture_output=True, check=True)
            subprocess.run(
                ["git", "config", "user.email", "t@example.com"],
                cwd=ws,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "t"],
                cwd=ws,
                check=True,
            )
            (ws / "old.txt").write_text("a", encoding="utf-8")
            subprocess.run(["git", "add", "old.txt"], cwd=ws, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=ws, check=True)
            subprocess.run(
                ["git", "mv", "old.txt", "new.txt"],
                cwd=ws,
                check=True,
            )
            st = subprocess.run(
                ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                cwd=ws,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            parsed = _paths_from_porcelain_z(st.stdout or "")
            self.assertIn("old.txt", parsed)
            self.assertIn("new.txt", parsed)

    def test_skips_protected_env(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            subprocess.run(["git", "init"], cwd=ws, capture_output=True, check=True)
            (ws / ".env").write_text("SECRET=1\n", encoding="utf-8")
            subprocess.run(
                ["git", "config", "user.email", "t@example.com"],
                cwd=ws,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "t"],
                cwd=ws,
                check=True,
            )
            r = tool_git_commit(ws, "test", PermissionMode.EDIT)
            self.assertFalse(r["success"])
            self.assertIn("protected", r["error"].lower())
            status = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=ws,
                capture_output=True,
                text=True,
            )
            self.assertIn(".env", status.stdout or "")


if __name__ == "__main__":
    unittest.main()