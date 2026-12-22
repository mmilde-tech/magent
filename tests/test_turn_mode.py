from __future__ import annotations

import unittest

from magent import config
from magent.core.turn_mode import (
    compute_turn_mode_state,
    primary_mode_key,
    turn_activity_note,
)


class TurnModeTests(unittest.TestCase):
    def test_surgical_visual_mode(self) -> None:
        prev = config.HARNESS_SIMPLE_MODES
        config.HARNESS_SIMPLE_MODES = False
        try:
            state = compute_turn_mode_state(
                "fix contrast on .card text (css only)",
                workspace=__import__("pathlib").Path("."),
                ask_mode=False,
                vision_bridged=False,
                file_scope_active=False,
            )
            self.assertTrue(state.contrast_edit_turn)
            self.assertEqual(primary_mode_key(state, ask_mode=False), "surgical_visual")
            note = turn_activity_note(state, ask_mode=False)
            assert note is not None
            self.assertIn("Surgical visual", note)
        finally:
            config.HARNESS_SIMPLE_MODES = prev

    def test_ask_mode_wins_over_read_only(self) -> None:
        state = compute_turn_mode_state(
            "what does main.py do?",
            workspace=__import__("pathlib").Path("."),
            ask_mode=True,
            vision_bridged=False,
            file_scope_active=False,
        )
        self.assertEqual(primary_mode_key(state, ask_mode=True), "ask")


if __name__ == "__main__":
    unittest.main()