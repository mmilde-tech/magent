from __future__ import annotations

import unittest

from magent.core.edit_string_normalize import (
    denormalize_llm_tool_string,
    patch_lines_equivalent,
    resolve_edit_quotes_for_match,
    strip_copied_read_file_line_numbers,
)
from magent.tools.patch_apply import apply_unified_patch_to_text


class EditStringNormalizeTests(unittest.TestCase):
    def test_denormalize_quotes(self) -> None:
        raw = '[data-theme=\\"dark\\"] .chart-card {'
        self.assertEqual(denormalize_llm_tool_string(raw), '[data-theme="dark"] .chart-card {')

    def test_shorthand_background(self) -> None:
        self.assertTrue(
            patch_lines_equivalent(
                "    background-color: var(--bg-secondary);",
                "    background: var(--bg-secondary);",
            )
        )

    def test_strip_read_file_line_numbers(self) -> None:
        quoted = "12: function main() {\n13:   return 1;\n14: }\n"
        got, did = strip_copied_read_file_line_numbers(quoted)
        self.assertTrue(did)
        self.assertEqual(got, "function main() {\n  return 1;\n}\n")

    def test_keep_object_keys_with_indent(self) -> None:
        body = "  12: foo,\n  13: bar,\n"
        got, did = strip_copied_read_file_line_numbers(body)
        self.assertFalse(did)
        self.assertEqual(got, body)

    def test_keep_non_sequential_numbers(self) -> None:
        body = "12: a\n99: b\n"
        got, did = strip_copied_read_file_line_numbers(body)
        self.assertFalse(did)
        self.assertEqual(got, body)

    def test_resolve_quotes_prefers_raw_disk_text(self) -> None:
        disk = "200: first\n201: second\n"
        old, new, mode, stripped = resolve_edit_quotes_for_match(
            disk, "200: first", "200: updated"
        )
        self.assertEqual(mode, "exact")
        self.assertFalse(stripped)
        self.assertEqual(old, "200: first")
        self.assertEqual(new, "200: updated")

    def test_resolve_quotes_strips_read_file_prefixes_when_needed(self) -> None:
        disk = "function main() {\n  return 1;\n}\n"
        old, new, mode, stripped = resolve_edit_quotes_for_match(
            disk,
            "1: function main() {\n2:   return 1;\n3: }",
            "1: function main() {\n2:   return 2;\n3: }",
        )
        self.assertEqual(mode, "stripped_line_numbers")
        self.assertTrue(stripped)
        self.assertIn("return 1", old)

    def test_patch_applies_with_overescaped_context(self) -> None:
        css = ".a {\n    background: red;\n}\n"
        patch = (
            "@@ -1,3 +1,3 @@\n"
            " .a {\n"
            '-    background: red;\n'
            '+    background: blue;\n'
            " }\n"
        )
        out, err = apply_unified_patch_to_text(css, patch)
        self.assertIsNone(err)
        self.assertIn("blue", out or "")


if __name__ == "__main__":
    unittest.main()