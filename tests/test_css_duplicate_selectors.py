# Copyright (c) 2026 M.Milde <m.milde@gmail.com>

from __future__ import annotations

import unittest

from tools.verification import lint_css, tool_validate_syntax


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