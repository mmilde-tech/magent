# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.core.intent_signals import (
    turn_layout_edit_suffix,
    user_layout_edit_turn,
    user_scoped_edit_turn,
    user_web_repair_turn,
)
from magent import config
from magent.core.turn_mode import build_turn_mode_report, compute_turn_mode_state


class LayoutEditIntentTests(unittest.TestCase):
    def test_footer_header_prompts_are_layout_not_web_repair(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            msg = (
                "Finish fixing the test page footer position and header "
                "content alignment in index.html and styles.css only."
            )
            self.assertTrue(user_layout_edit_turn(msg, ws))
            self.assertFalse(user_web_repair_turn(msg, ws))
            self.assertTrue(user_scoped_edit_turn(msg, ws))
            prev = config.HARNESS_SIMPLE_MODES
            config.HARNESS_SIMPLE_MODES = False
            try:
                state = compute_turn_mode_state(
                    msg, ws, ask_mode=False, vision_bridged=False, file_scope_active=False
                )
                report = build_turn_mode_report(msg, state, ask_mode=False)
            finally:
                config.HARNESS_SIMPLE_MODES = prev
            self.assertEqual(report.primary_mode, "layout_edit")
            self.assertEqual(report.max_iterations, 12)
            self.assertIn("flexbox", turn_layout_edit_suffix(msg, ws).lower())

    def test_broken_toggle_stays_web_repair(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            msg = "fix the broken theme toggle in scripts.js"
            self.assertTrue(user_web_repair_turn(msg, ws))
            self.assertFalse(user_layout_edit_turn(msg, ws))


if __name__ == "__main__":
    unittest.main()