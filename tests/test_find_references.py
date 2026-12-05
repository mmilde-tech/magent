# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.find_references import tool_find_references


class FindReferencesTests(unittest.TestCase):
    def test_finds_js_and_html_usages(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "app.js").write_text(
                "function load() {}\nexport { load };\n",
                encoding="utf-8",
            )
            (ws / "index.html").write_text(
                '<button id="reset">R</button>\n<div class="card primary"></div>',
                encoding="utf-8",
            )
            r = tool_find_references(ws, "load")
            self.assertTrue(r["success"])
            files = {b["file"] for b in r["references"]}
            self.assertIn("app.js", files)
            r2 = tool_find_references(ws, "reset")
            self.assertTrue(r2["success"])
            self.assertTrue(any(x["file"] == "index.html" for x in r2["references"]))


if __name__ == "__main__":
    unittest.main()