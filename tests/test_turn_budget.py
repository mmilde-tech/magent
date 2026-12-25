# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from magent import config
from magent.core.fix_plan import FixIssue, FixPlanState
from magent.core.harness_mode import max_iterations_with_fix_plan
from magent.core.harness_progress import maybe_extend_step_budget
from magent.core.stability_guidance import usages_first_suffix
from magent.core.turn_budget import (
    edit_turn_should_retry_without_tools,
    strategy_pivot_due,
)
from magent.evals.edit_repair.runner import LiveResult, recorded_eval_model


class _UI:
    def activity_note(self, _msg: str) -> None:
        return None


class TurnBudgetTests(unittest.TestCase):
    def test_pivot_once_when_still_searching(self) -> None:
        self.assertTrue(
            strategy_pivot_due(
                iteration=config.EDIT_STRATEGY_PIVOT_AT,
                pivoted=False,
                read_only=False,
                ask_mode=False,
                successful_edits=0,
            )
        )
        self.assertFalse(
            strategy_pivot_due(
                iteration=config.EDIT_STRATEGY_PIVOT_AT,
                pivoted=True,
                read_only=False,
                ask_mode=False,
                successful_edits=0,
            )
        )
        self.assertFalse(
            strategy_pivot_due(
                iteration=config.EDIT_STRATEGY_PIVOT_AT,
                pivoted=False,
                read_only=False,
                ask_mode=False,
                successful_edits=1,
            )
        )

    def test_fix_plan_and_progress_stay_inside_edit_cap(self) -> None:
        prev_harness = config.MAX_HARNESS_EDIT_ITERATIONS
        prev_agent = config.MAX_AGENT_ITERATIONS
        prev_simple = config.HARNESS_SIMPLE_MODES
        config.HARNESS_SIMPLE_MODES = True
        config.MAX_HARNESS_EDIT_ITERATIONS = 26
        config.MAX_AGENT_ITERATIONS = 50
        try:
            plan = FixPlanState(
                issues=[
                    FixIssue("a", "a.py", "f", "broken", "fix"),
                    FixIssue("b", "b.py", "g", "broken", "fix"),
                    FixIssue("c", "c.py", "h", "broken", "fix"),
                ]
            )
            self.assertLessEqual(max_iterations_with_fix_plan(26, plan), 26)
            extended = maybe_extend_step_budget(
                iter_limit=20, ui=_UI(), reason="file edited"
            )
            self.assertLessEqual(extended, 26)
        finally:
            config.MAX_HARNESS_EDIT_ITERATIONS = prev_harness
            config.MAX_AGENT_ITERATIONS = prev_agent
            config.HARNESS_SIMPLE_MODES = prev_simple

    def test_first_reply_without_tools_retries_once_on_edit_task(self) -> None:
        task = (
            "src/cart.py raises KeyError when the cart is empty — "
            "removing the last item should not crash."
        )
        self.assertTrue(
            edit_turn_should_retry_without_tools(
                iteration=1,
                ask_mode=False,
                read_only=False,
                already_retried=False,
                user_text=task,
            )
        )
        self.assertFalse(
            edit_turn_should_retry_without_tools(
                iteration=1,
                ask_mode=False,
                read_only=False,
                already_retried=True,
                user_text=task,
            )
        )
        self.assertFalse(
            edit_turn_should_retry_without_tools(
                iteration=1,
                ask_mode=False,
                read_only=False,
                already_retried=False,
                user_text="what does this repo do?",
            )
        )
        css_task = (
            "The main page title looks gray like the small subtitles under cards. "
            "I wanted the big title to be blue without changing how card subtitles look."
        )
        self.assertTrue(
            edit_turn_should_retry_without_tools(
                iteration=1,
                ask_mode=False,
                read_only=False,
                already_retried=False,
                user_text=css_task,
            )
        )

    def test_usages_suffix_only_for_shared_edits(self) -> None:
        css = usages_first_suffix(
            "I wanted the big title to be blue without changing how card subtitles look."
        )
        self.assertIn("find_references", css)
        self.assertIn("shared rule", css)
        rename = usages_first_suffix(
            "pricing.py was refactored but something still imports the old symbol name."
        )
        self.assertIn("[mAgent usages]", rename)
        self.assertEqual(
            usages_first_suffix(
                "The chart only shows two bars but there are three data points."
            ),
            "",
        )

    def test_recorded_model_prefers_row_over_unknown(self) -> None:
        prev = getattr(config, "MODEL_ID", None)
        config.MODEL_ID = ""
        row = LiveResult(
            fixture="ts_missing_null_check",
            fixed=False,
            regressed=False,
            skipped=False,
            model="qwen-coder",
        )
        try:
            with patch.dict(os.environ, {"MAGENT_MODEL": ""}):
                self.assertEqual(recorded_eval_model("unknown", [row]), "qwen-coder")
                self.assertEqual(recorded_eval_model("", [row]), "qwen-coder")
            self.assertEqual(recorded_eval_model("qwen-coder", []), "qwen-coder")
        finally:
            config.MODEL_ID = prev


if __name__ == "__main__":
    unittest.main()
