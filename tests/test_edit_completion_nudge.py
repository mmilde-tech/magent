from __future__ import annotations

import unittest

from magent.core.edit_completion_nudge import should_offer_completion_nudge
from magent.core.fix_plan import FixPlanState, FixIssue


class EditCompletionNudgeTests(unittest.TestCase):
    def test_web_repair_never(self) -> None:
        self.assertFalse(
            should_offer_completion_nudge(
                minimal_edit_turn=True,
                layout_edit_turn=False,
                ui_feature_turn=False,
                web_repair_turn=True,
                fix_plan_state=None,
                syntax_valid=True,
                successful_edits=3,
                touched_path_count=2,
            )
        )

    def test_layout_needs_two_edits(self) -> None:
        self.assertFalse(
            should_offer_completion_nudge(
                minimal_edit_turn=False,
                layout_edit_turn=True,
                ui_feature_turn=False,
                web_repair_turn=False,
                fix_plan_state=None,
                syntax_valid=True,
                successful_edits=1,
                touched_path_count=1,
            )
        )
        self.assertTrue(
            should_offer_completion_nudge(
                minimal_edit_turn=False,
                layout_edit_turn=True,
                ui_feature_turn=False,
                web_repair_turn=False,
                fix_plan_state=None,
                syntax_valid=True,
                successful_edits=2,
                touched_path_count=2,
            )
        )

    def test_fix_plan_open_blocks(self) -> None:
        plan = FixPlanState(
            issues=[FixIssue(id="1", file="a.js", symbol_or_lines="", problem="x", fix="y")]
        )
        self.assertFalse(
            should_offer_completion_nudge(
                minimal_edit_turn=True,
                layout_edit_turn=False,
                ui_feature_turn=False,
                web_repair_turn=False,
                fix_plan_state=plan,
                syntax_valid=True,
                successful_edits=2,
                touched_path_count=1,
            )
        )


if __name__ == "__main__":
    unittest.main()