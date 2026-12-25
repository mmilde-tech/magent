# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.core.intent_signals import user_scoped_edit_turn, user_web_repair_turn


class WebRepairIntentTests(unittest.TestCase):
    def test_fix_scripts_js(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            self.assertTrue(user_web_repair_turn("fix the theme toggle in scripts.js", ws))
            self.assertFalse(user_scoped_edit_turn("fix the theme toggle in scripts.js", ws))

    def test_not_smoke_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            self.assertFalse(
                user_web_repair_turn("fix contrast and run smoke on h1", ws)
            )

    def test_add_section_not_repair(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            self.assertFalse(user_web_repair_turn("add a hero section", ws))

    def test_broken_generator_routes_web_repair_not_surgical_visual(self) -> None:
        from magent.core.intent_signals import user_contrast_edit_task
        from magent.core.turn_mode import build_turn_mode_report, compute_turn_mode_state

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            msg = (
                "the gradient generator is broken! position and opacity controls "
                "are moving but does not change the gradient in the preview section."
            )
            self.assertTrue(user_web_repair_turn(msg, ws))
            self.assertFalse(user_contrast_edit_task(msg, ws))
            state = compute_turn_mode_state(
                msg, ws, ask_mode=False, vision_bridged=False, file_scope_active=False
            )
            report = build_turn_mode_report(msg, state, ask_mode=False)
            self.assertEqual(report.primary_mode, "web_repair")
            from magent import config

            if config.HARNESS_SIMPLE_MODES:
                self.assertEqual(
                    report.max_iterations, config.MAX_HARNESS_EDIT_ITERATIONS
                )
                self.assertGreaterEqual(report.max_iterations, 20)
            else:
                self.assertGreaterEqual(report.max_iterations, 28)

    def test_form_control_repair_not_layout_edit(self) -> None:
        from magent.core.intent_signals import user_layout_edit_turn

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            msg = "fix broken opacity slider and preview in scripts.js"
            self.assertTrue(user_web_repair_turn(msg, ws))
            self.assertFalse(user_layout_edit_turn(msg, ws))


if __name__ == "__main__":
    unittest.main()