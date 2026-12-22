from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.core.edit_evals_autocheck import (
    auto_verify_mode_for_turn,
    harness_paths_touched,
    should_block_turn_on_auto_verify_failure,
    user_edit_eval_intent,
)


class EditEvalsAutocheckTests(unittest.TestCase):
    def test_harness_paths_requires_magent_install(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "core").mkdir()
            (ws / "core" / "foo.py").write_text("x=1\n", encoding="utf-8")
            self.assertFalse(harness_paths_touched({"core/foo.py"}, ws))
        magent = Path(__file__).resolve().parents[1]
        self.assertTrue(harness_paths_touched({"magent/core/execution_loop.py"}, magent))
        self.assertFalse(harness_paths_touched({"js/app.js"}, magent))

    def test_mode_selection(self) -> None:
        magent = Path(__file__).resolve().parents[1]
        self.assertEqual(auto_verify_mode_for_turn({"magent/core/foo.py"}, magent), "plumbing")
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            self.assertEqual(auto_verify_mode_for_turn({"index.html"}, ws), "workspace")

    def test_user_nav_not_eval_intent(self) -> None:
        self.assertFalse(user_edit_eval_intent("verify my changes to the nav"))

    def test_block_workspace_syntax_only(self) -> None:
        result = {
            "success": False,
            "json": {"syntax_failed": [{"path": "a.js", "error": "x"}]},
        }
        self.assertTrue(
            should_block_turn_on_auto_verify_failure(
                "workspace", {"a.js"}, result, None
            )
        )
        result2 = {
            "success": False,
            "json": {"tests_ran": True, "tests_passed": False, "syntax_failed": []},
        }
        self.assertFalse(
            should_block_turn_on_auto_verify_failure(
                "workspace", {"a.js"}, result2, None
            )
        )

    def test_block_harness_fixture_fail(self) -> None:
        magent = Path(__file__).resolve().parents[1]
        result = {
            "success": False,
            "json": {"fixtures": {"success": False}, "workspace": {"syntax_failed": []}},
        }
        self.assertTrue(
            should_block_turn_on_auto_verify_failure(
                "plumbing", {"magent/core/foo.py"}, result, magent
            )
        )


if __name__ == "__main__":
    unittest.main()