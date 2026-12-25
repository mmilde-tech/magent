from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.core.read_before_edit import read_before_edit_block_reason, read_stale_block_reason


class ReadStaleGuardTests(unittest.TestCase):
    def test_stale_after_disk_change(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            f = ws / "a.py"
            f.write_text("v1\n", encoding="utf-8")
            digests: dict[str, str] = {}
            from magent.core.file_digest import record_path_read_digest

            record_path_read_digest(digests, ws, "a.py")
            f.write_text("v2\n", encoding="utf-8")
            err = read_stale_block_reason(ws, "a.py", digests)
            self.assertIsNotNone(err)
            self.assertIn("changed", err.lower())

    def test_block_includes_stale(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            f = ws / "b.py"
            f.write_text("one\n", encoding="utf-8")
            digests: dict[str, str] = {}
            from magent.core.file_digest import record_path_read_digest

            record_path_read_digest(digests, ws, "b.py")
            f.write_text("two\n", encoding="utf-8")
            paths = {"b.py"}
            err = read_before_edit_block_reason(
                ws,
                "b.py",
                paths,
                tool="edit_file",
                allow_create_without_read=True,
                path_digests=digests,
            )
            self.assertIsNotNone(err)


if __name__ == "__main__":
    unittest.main()