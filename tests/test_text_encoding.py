# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.tools import filesystem as fs
from magent.tools.text_encoding import TextReadFailure, decode_text_bytes, read_workspace_text_file


class TextEncodingTests(unittest.TestCase):
    def test_binary_rejected(self) -> None:
        data = b"\x00\x01\x02hello"
        self.assertIsInstance(decode_text_bytes(data), TextReadFailure)

    def test_utf8_and_bom(self) -> None:
        plain = decode_text_bytes("café".encode("utf-8"))
        self.assertEqual(plain.text, "café")
        self.assertEqual(plain.encoding, "utf-8")
        bom = decode_text_bytes(b"\xef\xbb\xbfok")
        self.assertEqual(bom.text, "ok")
        self.assertEqual(bom.encoding, "utf-8-sig")

    def test_read_file_rejects_binary(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "bin.dat").write_bytes(b"\x00\xff\xfe")
            r = fs.tool_read_file(ws, "bin.dat", PermissionMode.EDIT)
            self.assertFalse(r["success"])
            self.assertTrue(r.get("binary"))

    def test_edit_preserves_cp1252_byte(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "legacy.txt").write_bytes(b"Euro \x80 sign\n")
            read = read_workspace_text_file(ws / "legacy.txt")
            self.assertNotIsInstance(read, TextReadFailure)
            assert not isinstance(read, TextReadFailure)
            r = fs.tool_edit_file(
                ws,
                "legacy.txt",
                read.text.strip(),
                read.text.replace("Euro", "EURO").strip() + "\n",
                PermissionMode.EDIT,
                False,
                None,
            )
            self.assertTrue(r["success"], r)
            roundtrip = (ws / "legacy.txt").read_bytes()
            self.assertIn(b"\x80", roundtrip)


if __name__ == "__main__":
    unittest.main()