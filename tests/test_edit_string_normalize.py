from __future__ import annotations

import unittest

from core.edit_string_normalize import denormalize_llm_tool_string, patch_lines_equivalent
from tools.patch_apply import apply_unified_patch_to_text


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