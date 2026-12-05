# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.builtin_web_smoke import collect_smoke_html_pages, resolve_primary_smoke_page


class SmokeHtmlPagesTests(unittest.TestCase):
    def test_collects_touched_and_index(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            (ws / "about.html").write_text("<html></html>", encoding="utf-8")
            pages = collect_smoke_html_pages(ws, ["about.html"])
            self.assertIn("index.html", pages)
            self.assertIn("about.html", pages)

    def test_about_only_without_index(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "about.html").write_text("<html></html>", encoding="utf-8")
            pages = collect_smoke_html_pages(ws, ["about.html"])
            self.assertEqual(pages, ["about.html"])
            self.assertEqual(resolve_primary_smoke_page(ws, ["about.html"]), "about.html")

    def test_css_only_still_includes_index_for_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            pages = collect_smoke_html_pages(ws, ["css/styles.css"])
            self.assertEqual(pages, ["index.html"])


if __name__ == "__main__":
    unittest.main()