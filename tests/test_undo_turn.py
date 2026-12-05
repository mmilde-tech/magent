# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from security.backups import BackupStore


class UndoTurnTests(unittest.TestCase):
    def test_undo_whole_turn(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            a = ws / "a.txt"
            b = ws / "b.txt"
            a.write_text("alpha", encoding="utf-8")
            store = BackupStore(ws)
            start = len(store.changes)
            store.backup_before_write(a, "a.txt", "edit_file")
            a.write_text("alpha2", encoding="utf-8")
            new_b = ws / "b.txt"
            new_b.write_text("new", encoding="utf-8")
            store.record_created_file("b.txt")
            result = store.undo_changes_from(start)
            self.assertTrue(result["success"])
            self.assertEqual(a.read_text(encoding="utf-8"), "alpha")
            self.assertFalse(b.is_file())
            store2 = BackupStore(ws)
            self.assertEqual(len(store2.changes), start)


if __name__ == "__main__":
    unittest.main()