from __future__ import annotations

import unittest

from magent.core.turn_integrity import (
    smoke_should_auto_retry,
    smoke_vision_skip_blocks_turn,
    touched_includes_web_surface,
    user_visual_qa_intent,
)
from magent.tools.builtin_web_smoke import format_smoke_user_choice_prompt
from magent.tools.project_verify import VerifyGateReport
from magent.tools.web_smoke_vision import vision_issue_is_advisory


class SmokeScopeTests(unittest.TestCase):
    def test_footer_add_no_auto_retry(self) -> None:
        self.assertFalse(smoke_should_auto_retry("add a footer to the test page"))

    def test_surgical_contrast_skips_auto_smoke(self) -> None:
        self.assertFalse(smoke_should_auto_retry("fix contrast on the cards"))

    def test_explicit_smoke_qa_retries(self) -> None:
        self.assertTrue(smoke_should_auto_retry("/smoke and fix contrast issues you find"))

    def test_fix_intent_retries(self) -> None:
        self.assertTrue(smoke_should_auto_retry("repair the broken theme toggle"))

    def test_generic_fix_without_visual_does_not_auto_smoke(self) -> None:
        self.assertFalse(smoke_should_auto_retry("fix the page header layout"))
        self.assertFalse(smoke_should_auto_retry("improve the navigation bar"))

    def test_touched_html_triggers_web_surface(self) -> None:
        self.assertTrue(touched_includes_web_surface({"index.html"}))
        self.assertFalse(touched_includes_web_surface({"README.md"}))

    def test_non_vlm_skip_blocks_when_web_edit_required(self) -> None:
        vision = {
            "skipped": True,
            "reason": "model google/gemma-4-e4b does not support vision",
        }
        self.assertTrue(
            smoke_vision_skip_blocks_turn(
                vision,
                skip_non_vlm=True,
                require_vision_on_web_edit=True,
                web_surface_touched=True,
            )
        )
        self.assertFalse(
            smoke_vision_skip_blocks_turn(
                vision,
                skip_non_vlm=True,
                require_vision_on_web_edit=True,
                web_surface_touched=False,
            )
        )
        self.assertFalse(
            smoke_vision_skip_blocks_turn(
                vision,
                skip_non_vlm=True,
                require_vision_on_web_edit=False,
                web_surface_touched=True,
            )
        )

    def test_css_animation_swap_is_not_visual_qa(self) -> None:
        self.assertFalse(
            user_visual_qa_intent("change the first loading animation with another")
        )

    def test_vision_missing_dark_shot_is_advisory(self) -> None:
        self.assertTrue(
            vision_issue_is_advisory(
                "Only one screenshot was provided; unable to check for theme consistency"
            )
        )
        self.assertFalse(vision_issue_is_advisory("dark text on dark background in header"))

    def test_choice_prompt_mentions_allow_deny(self) -> None:
        report = VerifyGateReport(config_path=None, title="web smoke")
        report.failures.append({"name": "contrast", "error": "card text low contrast"})
        text = format_smoke_user_choice_prompt(report)
        self.assertIn("Allow", text)
        self.assertIn("Deny", text)


if __name__ == "__main__":
    unittest.main()