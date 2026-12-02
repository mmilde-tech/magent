from __future__ import annotations

import unittest

from core.edit_evals_autocheck import (
    auto_verify_mode_for_turn,
    harness_paths_touched,
    should_block_turn_on_auto_verify_failure,
)


class EditEvalsAutocheckTests(unittest.TestCase):
    def test_harness_paths(self) -> None:
        self.assertTrue(harness_paths_touched({"core/execution_loop.py"}))
        self.assertFalse(harness_paths_touched({"js/app.js"}))

    def test_mode_selection(self) -> None:
        self.assertEqual(auto_verify_mode_for_turn({"core/foo.py"}), "plumbing")
        self.assertEqual(auto_verify_mode_for_turn({"index.html"}), "workspace")

    def test_block_workspace_syntax_only(self) -> None:
        result = {
            "success": False,
            "json": {"syntax_failed": [{"path": "a.js", "error": "x"}]},
        }
        self.assertTrue(
            should_block_turn_on_auto_verify_failure(
                "workspace", {"a.js"}, result
            )
        )
        result2 = {
            "success": False,
            "json": {"tests_ran": True, "tests_passed": False, "syntax_failed": []},
        }
        self.assertFalse(
            should_block_turn_on_auto_verify_failure(
                "workspace", {"a.js"}, result2
            )
        )

    def test_block_harness_fixture_fail(self) -> None:
        result = {
            "success": False,
            "json": {"fixtures": {"success": False}, "workspace": {"syntax_failed": []}},
        }
        self.assertTrue(
            should_block_turn_on_auto_verify_failure(
                "plumbing", {"core/foo.py"}, result
            )
        )


if __name__ == "__main__":
    unittest.main()