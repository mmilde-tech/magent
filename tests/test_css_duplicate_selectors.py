# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

from tools.verification import (
    lint_css,
    remove_css_duplicate_selectors,
    tool_fix_css_duplicate_selectors,
    tool_validate_syntax,
)


class CssDuplicateSelectorTests(unittest.TestCase):
    def test_flags_duplicate_rule(self) -> None:
        css = """
.a { color: red; }
.a { color: blue; }
"""
        issues = lint_css(css)
        self.assertTrue(any("Duplicate selector" in i for i in issues))

    def test_allows_same_selector_in_different_media(self) -> None:
        css = """
@media (max-width: 600px) {
  .a { color: red; }
}
@media (min-width: 601px) {
  .a { color: blue; }
}
"""
        issues = lint_css(css)
        self.assertFalse(any("Duplicate selector" in i for i in issues))

    def test_remove_duplicate_blocks(self) -> None:
        css = (
            ".header-nav a {\n"
            "    display: flex;\n"
            "}\n"
            "\n"
            ".header-nav a {\n"
            "    display: block;\n"
            "}\n"
        )
        fixed, n, _notes = remove_css_duplicate_selectors(css)
        self.assertEqual(n, 1)
        self.assertEqual(fixed.count(".header-nav a {"), 1)
        self.assertNotIn("display: block", fixed)

    def test_fix_tool_on_disk(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            p = ws / "styles.css"
            p.write_text(
                ".x { color: red; }\n.x { color: blue; }\n",
                encoding="utf-8",
            )
            out = tool_fix_css_duplicate_selectors(ws, "styles.css")
            self.assertTrue(out.get("success"))
            self.assertEqual(out.get("removed_rules"), 1)
            self.assertTrue(tool_validate_syntax(ws, "styles.css").get("valid"))

    def test_validate_syntax_invalid(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            p = ws / "styles.css"
            p.write_text(
                ".dropdown-menu a:hover { color: white; }\n"
                ".dropdown-menu a:hover { color: white; }\n",
                encoding="utf-8",
            )
            out = tool_validate_syntax(ws, "styles.css")
            self.assertFalse(out.get("valid"))
            self.assertTrue(any("Duplicate" in str(e) for e in (out.get("errors") or [])))


if __name__ == "__main__":
    unittest.main()