# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.tools.filesystem import tool_find_files


class FindFilesTests(unittest.TestCase):
    def test_substring_match(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "src").mkdir()
            (ws / "src" / "CheckoutFlow.ts").write_text("x", encoding="utf-8")
            (ws / "src" / "cart.ts").write_text("y", encoding="utf-8")
            res = tool_find_files(ws, "checkout", ".", limit=10)
            self.assertTrue(res.get("success"))
            paths = [m["path"] for m in res.get("matches") or []]
            self.assertTrue(any("Checkout" in p for p in paths))


if __name__ == "__main__":
    unittest.main()