# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

from core.edit_failure_ladder import ladder_nudge


class EditFailureLadderTests(unittest.TestCase):
    def test_uses_tool_name_not_generic_edit_file(self) -> None:
        msg = ladder_nudge(
            path="app.js",
            tool_name="apply_patch",
            attempt=1,
            error="context mismatch",
            has_excerpt=True,
            result={"closest_excerpt": "function x() {}", "closest_excerpt_start_line": 4, "closest_excerpt_end_line": 6},
        )
        self.assertIsNotNone(msg)
        assert msg is not None
        self.assertIn("apply_patch", msg)
        self.assertNotIn("replace_lines", msg)
        self.assertNotIn("write_file", msg)

    def test_attempt_three_stops(self) -> None:
        msg = ladder_nudge(
            path="a.py",
            tool_name="edit_file",
            attempt=3,
            error="x",
            has_excerpt=False,
        )
        self.assertIsNotNone(msg)
        assert msg is not None
        self.assertIn("Do not rewrite the whole file", msg)
        self.assertIn("stop and tell the user", msg)


if __name__ == "__main__":
    unittest.main()