from __future__ import annotations

import unittest

from magent.core.syntax_remediation import (
    errors_are_css_duplicates_only,
    patch_failure_extra_hint,
    remediation_hints,
    syntax_gate_remediation_lines,
)


class SyntaxRemediationTests(unittest.TestCase):
    def test_duplicate_only_detector(self) -> None:
        self.assertTrue(
            errors_are_css_duplicates_only(
                ["Duplicate selector (first at line 1, again at line 2): .a"]
            )
        )
        self.assertFalse(
            errors_are_css_duplicates_only(
                ["Duplicate selector …", "Line 3: unexpected token"]
            )
        )

    def test_patch_escape_hint(self) -> None:
        err = (
            'context mismatch: expected \'[data-theme=\\\\"dark\\\\"]\' but file has '
            '[data-theme="dark"]'
        )
        hint = patch_failure_extra_hint(err)
        self.assertIn("escape", hint.lower())

    def test_css_duplicate_suggests_tool(self) -> None:
        hints = remediation_hints(
            "styles.css",
            ['Duplicate selector (first at line 1, again at line 5): .a'],
        )
        self.assertTrue(any("fix_css_duplicate_selectors" in h for h in hints))

    def test_generic_syntax_hint(self) -> None:
        hints = remediation_hints("foo.py", ["Line 3: unexpected token"])
        self.assertTrue(any("replace_lines" in h or "edit_file" in h for h in hints))

    def test_gate_lines_dedupe(self) -> None:
        failures = [
            {
                "path": "a.css",
                "errors": ["Duplicate selector (first at line 1, again at line 2): .x"],
            },
            {
                "path": "b.css",
                "errors": ["Duplicate selector (first at line 1, again at line 2): .y"],
            },
        ]
        lines = syntax_gate_remediation_lines(failures)
        self.assertGreaterEqual(len(lines), 2)


if __name__ == "__main__":
    unittest.main()