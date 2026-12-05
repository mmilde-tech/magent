# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

from core.guidance_merge import merge_guidance_notes


class GuidanceMergeTests(unittest.TestCase):
    def test_priority_syntax_first(self) -> None:
        out = merge_guidance_notes(
            [
                "fix plan: focus on app.js",
                "validate_syntax on app.js: unexpected token",
                "edit_file failed — retry",
            ]
        )
        self.assertLess(out.find("validate_syntax"), out.find("edit_file"))
        self.assertIn("fix plan", out)

    def test_three_notes_all_present_under_cap(self) -> None:
        a = "edit left syntax errors in styles.css"
        b = "run_tests regression: test_foo failed"
        c = "edit_file failed on app.js"
        out = merge_guidance_notes([a, b, c])
        self.assertIn(a, out)
        self.assertIn("syntax errors", out)
        self.assertIn("regression", out)
        self.assertIn("edit_file failed", out)
        self.assertLessEqual(len(out), 600)


if __name__ == "__main__":
    unittest.main()