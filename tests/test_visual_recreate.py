# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from magent.core.conversation import augment_user_text_for_visual_recreate
from magent.core.edit_file_scope import UserEditFileScope
from magent.core.harness_mode import derive_harness_mode, max_iterations_harness
from magent.core.intent_signals import user_has_edit_intent, user_vision_qa_intent, user_visual_recreate_intent
from magent.core.turn_integrity import user_explore_read_intent
from magent.core.turn_mode import compute_turn_mode_state, turn_activity_note
from magent.core.turn_setup import build_user_message_content
from magent.core.visual_recreate import (
    CompareResult,
    guidance_for_deltas,
    merge_design_spec,
    next_recreate_step,
    parse_compare_reply,
    slice_recreate_crops,
)
from magent.tools.builtin_web_smoke import capture_static_page_screenshot


DASH = (
    "Try to match the dashboard design with the attached example image as much as possible"
)


class VisualRecreateIntentTests(unittest.TestCase):
    def test_dashboard_sentence_is_an_edit_not_image_qa(self) -> None:
        self.assertTrue(user_visual_recreate_intent(DASH))
        self.assertTrue(user_has_edit_intent(DASH))
        self.assertFalse(user_vision_qa_intent(DASH, vision_summary_in_message=True))

    def test_match_the_design_from_the_image_is_recreate(self) -> None:
        msg = "match the design from the image"
        self.assertTrue(user_visual_recreate_intent(msg))
        self.assertFalse(user_vision_qa_intent(msg, vision_summary_in_message=True))

    def test_describe_image_stays_qa(self) -> None:
        msg = "[screenshot x.png] describe the image"
        self.assertFalse(user_visual_recreate_intent(msg))
        self.assertTrue(user_vision_qa_intent(msg, vision_summary_in_message=True))

    def test_fix_that_mentions_a_screenshot_stays_a_bugfix(self) -> None:
        msg = "the header color doesn't match the screenshot, fix it"
        self.assertFalse(user_visual_recreate_intent(msg))
        self.assertFalse(user_vision_qa_intent(msg, vision_summary_in_message=True))

    def test_screenshot_bugfix_is_not_a_full_recreate(self) -> None:
        msg = "[screenshot x.png] the accordion body is still visible when collapsed fix it"
        self.assertFalse(user_visual_recreate_intent(msg))
        self.assertFalse(user_vision_qa_intent(msg, vision_summary_in_message=True))

    def test_bridged_dashboard_is_edit_harness(self) -> None:
        from magent import config

        prev = config.HARNESS_SIMPLE_MODES
        config.HARNESS_SIMPLE_MODES = True
        try:
            state = compute_turn_mode_state(
                DASH
                + "\n---\n[Vision summary of attached image(s): shot.png]\nA list of cards.\n---\n",
                Path("."),
                ask_mode=False,
                vision_bridged=True,
                file_scope_active=False,
            )
            self.assertTrue(state.visual_recreate_turn)
            self.assertTrue(state.vision_fix_turn)
            self.assertFalse(state.vision_qa_turn)
            self.assertFalse(state.tool_free_turn)
            self.assertEqual(derive_harness_mode(state, ask_mode=False), "edit")
            self.assertGreater(max_iterations_harness(state, ask_mode=False), 6)
            note = turn_activity_note(state, ask_mode=False)
            self.assertIn("visual recreate", (note or "").lower())
            self.assertIn("Harness EDIT", note or "")
        finally:
            config.HARNESS_SIMPLE_MODES = prev
        self.assertFalse(user_explore_read_intent(DASH + "\nlist of requests"))

    def test_suffix_tells_the_coder_not_to_simplify(self) -> None:
        state = compute_turn_mode_state(
            DASH,
            Path("."),
            ask_mode=False,
            vision_bridged=True,
            file_scope_active=False,
            reference_attached=True,
        )
        text = build_user_message_content(
            DASH,
            [],
            state,
            UserEditFileScope(),
            Path("."),
            ask_mode=False,
        )
        self.assertIsInstance(text, str)
        assert isinstance(text, str)
        self.assertIn("[mAgent visual recreate]", text)
        self.assertIn("table stays a table", text)
        again = augment_user_text_for_visual_recreate(text)
        self.assertEqual(again, text)


class VisualRecreateSpecTests(unittest.TestCase):
    def test_merge_puts_crops_after_the_overview(self) -> None:
        merged = merge_design_spec("## Canvas\nsoft gray", [("top", "ATOP nav")])
        self.assertIn("## Canvas", merged)
        self.assertIn("### top", merged)
        self.assertIn("ATOP nav", merged)
        self.assertLess(merged.index("Canvas"), merged.index("top"))

    def test_wide_image_gets_a_right_rail_crop(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "ref.png"
            Image.new("RGB", (400, 200), (240, 240, 240)).save(src)
            crops = slice_recreate_crops(src, Path(tmp) / "crops")
        labels = [label for label, _path in crops]
        self.assertEqual(labels, ["top", "middle", "bottom", "right"])

    def test_portrait_image_skips_the_right_rail(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "ref.png"
            Image.new("RGB", (200, 400), (240, 240, 240)).save(src)
            crops = slice_recreate_crops(src, Path(tmp) / "crops")
        labels = [label for label, _path in crops]
        self.assertEqual(labels, ["top", "middle", "bottom"])


class VisualCompareTests(unittest.TestCase):
    def test_parse_json_deltas(self) -> None:
        raw = """```json
{"close_enough": false, "region": "requests table", "deltas": ["table became cards", "missing nav"]}
```"""
        parsed = parse_compare_reply(raw)
        self.assertFalse(parsed.skipped)
        self.assertFalse(parsed.close_enough)
        self.assertEqual(parsed.region, "requests table")
        self.assertEqual(len(parsed.deltas), 2)
        guide = guidance_for_deltas(parsed.region, parsed.deltas)
        self.assertIn("requests table", guide)
        self.assertIn("table became cards", guide)

    def test_empty_deltas_count_as_close_enough(self) -> None:
        parsed = parse_compare_reply('{"close_enough": false, "region": "header", "deltas": []}')
        self.assertTrue(parsed.close_enough)

    def test_bad_reply_is_skipped(self) -> None:
        parsed = parse_compare_reply("the page looks different in several ways")
        self.assertTrue(parsed.skipped)

    def test_continue_sends_one_region_back(self) -> None:
        fake = CompareResult(
            close_enough=False,
            region="requests table",
            deltas=["The table was replaced with stacked cards."],
        )
        with tempfile.TemporaryDirectory() as tmp:
            ref = Path(tmp) / "ref.png"
            ref.write_bytes(b"png")
            with patch("magent.core.visual_recreate.compare_built_page", return_value=fake):
                step = next_recreate_step(
                    enabled=True,
                    passes_done=0,
                    workspace=Path(tmp),
                    reference_images=[ref],
                    touched_paths={"index.html"},
                    successful_edits=1,
                )
        self.assertEqual(step.status, "continue")
        self.assertIn("requests table", step.guidance)
        self.assertIn("pass 1 of 3", step.activity)

    def test_skip_does_not_fail_the_turn(self) -> None:
        fake = CompareResult(skipped=True, reason="Chromium is not installed for Playwright")
        with tempfile.TemporaryDirectory() as tmp:
            ref = Path(tmp) / "ref.png"
            ref.write_bytes(b"png")
            with patch("magent.core.visual_recreate.compare_built_page", return_value=fake):
                step = next_recreate_step(
                    enabled=True,
                    passes_done=0,
                    workspace=Path(tmp),
                    reference_images=[ref],
                    touched_paths={"index.html"},
                    successful_edits=1,
                )
        self.assertEqual(step.status, "finish")
        self.assertIn("skipped", step.activity)
        self.assertEqual(step.guidance, "")

    def test_no_edits_does_not_compare(self) -> None:
        with patch("magent.core.visual_recreate.compare_built_page") as compare:
            step = next_recreate_step(
                enabled=True,
                passes_done=0,
                workspace=Path("."),
                reference_images=[Path("ref.png")],
                touched_paths={"index.html"},
                successful_edits=0,
            )
        compare.assert_not_called()
        self.assertEqual(step.status, "finish")
        self.assertEqual(step.activity, "")

    def test_missing_page_does_not_launch_a_browser(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            err = capture_static_page_screenshot(
                Path(tmp),
                "index.html",
                Path(tmp) / "out.png",
            )
        self.assertIn("missing page", err or "")


if __name__ == "__main__":
    unittest.main()
