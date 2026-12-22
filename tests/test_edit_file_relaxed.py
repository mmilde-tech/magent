# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.tools.filesystem import tool_edit_file


class EditFileRelaxedTests(unittest.TestCase):
    def test_relaxed_whitespace_match(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.css"
            path.write_text("--x: 1rem;\n--y: 2rem;\n", encoding="utf-8")
            old = config.EDIT_FILE_RELAXED_MATCH
            config.EDIT_FILE_RELAXED_MATCH = True
            try:
                res = tool_edit_file(
                    Path(td),
                    "a.css",
                    "  --x:   1rem;  ",
                    "  --x: 4px;  ",
                    PermissionMode.EDIT,
                )
            finally:
                config.EDIT_FILE_RELAXED_MATCH = old
            self.assertTrue(res.get("success"))
            self.assertEqual(res.get("match_mode"), "relaxed_whitespace")
            self.assertIn("4px", path.read_text(encoding="utf-8"))

    def test_strips_read_file_line_numbers_from_quote(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "app.js"
            path.write_text("function main() {\n  return 1;\n}\n", encoding="utf-8")
            res = tool_edit_file(
                Path(td),
                "app.js",
                "1: function main() {\n2:   return 1;\n3: }",
                "1: function main() {\n2:   return 2;\n3: }",
                PermissionMode.EDIT,
            )
            self.assertTrue(res.get("success"), res)
            self.assertEqual(res.get("match_mode"), "stripped_line_numbers")
            self.assertIn("return 2", path.read_text(encoding="utf-8"))

    def test_does_not_strip_line_numbers_when_raw_quote_matches_disk(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "data.yaml"
            path.write_text("200: first\n201: second\n", encoding="utf-8")
            res = tool_edit_file(
                Path(td),
                "data.yaml",
                "200: first",
                "200: updated",
                PermissionMode.EDIT,
            )
            self.assertTrue(res.get("success"), res)
            self.assertEqual(res.get("match_mode"), "exact")
            self.assertIn("200: updated", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()