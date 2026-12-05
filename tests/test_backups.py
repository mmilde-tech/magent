# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from security.backups import BackupStore


class BackupStoreTests(unittest.TestCase):
    def test_persist_and_reload_changes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            f = ws / "f.txt"
            f.write_text("v1", encoding="utf-8")
            store = BackupStore(ws)
            store.backup_before_write(f, "f.txt", "write_file")
            f.write_text("v2", encoding="utf-8")
            self.assertEqual(len(store.changes), 1)
            store2 = BackupStore(ws)
            self.assertEqual(len(store2.changes), 1)
            rb = store2.rollback("f.txt")
            self.assertTrue(rb["success"])
            self.assertEqual(f.read_text(encoding="utf-8"), "v1")

    def test_created_file_survives_reload(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            store = BackupStore(ws)
            new_f = ws / "new.txt"
            new_f.write_text("hello", encoding="utf-8")
            store.record_created_file("new.txt")
            store2 = BackupStore(ws)
            self.assertEqual(len(store2.changes), 1)
            self.assertEqual(store2.changes[0].operation, "created_file")
            rb = store2.rollback("new.txt")
            self.assertTrue(rb.get("removed_created_file"))
            self.assertFalse(new_f.is_file())


if __name__ == "__main__":
    unittest.main()