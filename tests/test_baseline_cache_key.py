from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from magent.core.test_baseline_cache_key import test_baseline_cache_key as workspace_baseline_cache_key


def _git(args: list[str], cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@unittest.skipUnless(shutil.which("git"), "git not on PATH")
class GitBaselineCacheKeyTests(unittest.TestCase):
    def test_untracked_file_in_new_folder_changes_key(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            _git(["init"], ws)
            _git(["config", "user.email", "t@test.local"], ws)
            _git(["config", "user.name", "t"], ws)
            (ws / "readme.txt").write_text("hi\n", encoding="utf-8")
            _git(["add", "readme.txt"], ws)
            _git(["commit", "-m", "init"], ws)
            key_clean = workspace_baseline_cache_key(ws)
            new_dir = ws / "newfolder"
            new_dir.mkdir()
            (new_dir / "data.py").write_text("x = 1\n", encoding="utf-8")
            key_with_untracked = workspace_baseline_cache_key(ws)
            self.assertNotEqual(key_clean, key_with_untracked)
            (new_dir / "data.py").write_text("x = 2\n", encoding="utf-8")
            key_after_edit = workspace_baseline_cache_key(ws)
            self.assertNotEqual(key_with_untracked, key_after_edit)


if __name__ == "__main__":
    unittest.main()