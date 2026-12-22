from __future__ import annotations

import unittest
from pathlib import Path

from magent import config
from magent.core.harness_mode import derive_harness_mode, max_iterations_harness
from magent.core.turn_mode import TurnModeState, build_turn_mode_report, compute_turn_mode_state


class HarnessModeTests(unittest.TestCase):
    def test_explore_vs_edit(self) -> None:
        st = TurnModeState(read_only_turn=True)
        self.assertEqual(derive_harness_mode(st, ask_mode=False), "explore")
        st2 = TurnModeState(web_repair_turn=True)
        self.assertEqual(derive_harness_mode(st2, ask_mode=False), "edit")

    def test_harness_report_field(self) -> None:
        prev = config.HARNESS_SIMPLE_MODES
        config.HARNESS_SIMPLE_MODES = True
        try:
            st = compute_turn_mode_state(
                "fix the slider in app.js",
                Path("."),
                ask_mode=False,
                vision_bridged=False,
                file_scope_active=False,
            )
            rep = build_turn_mode_report(
                "fix the slider", st, ask_mode=False, file_scope_summary=""
            )
            self.assertEqual(rep.harness_mode, "edit")
            self.assertIn("Harness EDIT", rep.activity_note or "")
        finally:
            config.HARNESS_SIMPLE_MODES = prev

    def test_simple_mode_iteration_cap(self) -> None:
        prev = config.HARNESS_SIMPLE_MODES
        prev_max = config.MAX_HARNESS_EDIT_ITERATIONS
        config.HARNESS_SIMPLE_MODES = True
        config.MAX_HARNESS_EDIT_ITERATIONS = 20
        try:
            st = TurnModeState(web_repair_turn=True, minimal_edit_turn=True)
            n = max_iterations_harness(st, ask_mode=False)
            self.assertEqual(n, 20)
            st_ro = TurnModeState(read_only_turn=True)
            n2 = max_iterations_harness(st_ro, ask_mode=False)
            self.assertEqual(n2, config.MAX_READ_TURN_ITERATIONS)
        finally:
            config.HARNESS_SIMPLE_MODES = prev
            config.MAX_HARNESS_EDIT_ITERATIONS = prev_max


if __name__ == "__main__":
    unittest.main()