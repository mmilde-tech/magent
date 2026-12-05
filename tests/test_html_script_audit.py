# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.verification import audit_html_sources


class HtmlScriptAuditTests(unittest.TestCase):
    def test_missing_script_src_reported(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(
                '<html><body><script src="js/scripts.js"></script></body></html>',
                encoding="utf-8",
            )
            issues = audit_html_sources(ws, ["index.html"])
            self.assertTrue(any("missing on disk" in i and "scripts.js" in i for i in issues))

    def test_existing_script_ok(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "js").mkdir()
            (ws / "js/app.js").write_text("console.log(1)", encoding="utf-8")
            (ws / "index.html").write_text(
                '<html><body><script src="js/app.js"></script></body></html>',
                encoding="utf-8",
            )
            issues = audit_html_sources(ws, ["index.html"])
            self.assertFalse(any("missing on disk" in i for i in issues))


if __name__ == "__main__":
    unittest.main()