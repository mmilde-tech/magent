# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""New pages get separate CSS/JS files; large inline scripts are only suggested for a split."""

import tempfile
import unittest
from pathlib import Path

from config import PermissionMode
from core.conversation import build_system_prompt


class WebFileLayoutPromptTests(unittest.TestCase):
    def test_new_and_existing_pages(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            empty = build_system_prompt(ws, PermissionMode.EDIT)
            self.assertIn("separate files (style.css, app.js)", empty)
            (ws / "index.html").write_text("<html></html>\n", encoding="utf-8")
            web = build_system_prompt(ws, PermissionMode.EDIT)
            self.assertIn("do not move it unasked", web)


if __name__ == "__main__":
    unittest.main()
