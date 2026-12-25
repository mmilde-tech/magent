# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.core.intent_signals import turn_ui_feature_suffix, user_ui_feature_turn
from magent import config
from magent.core.turn_mode import build_turn_mode_report, compute_turn_mode_state


class UiFeatureIntentTests(unittest.TestCase):
    def test_sidebar_collapse_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            msg = "create and add expand/collapse option to the sidebar"
            self.assertTrue(user_ui_feature_turn(msg, ws))
            prev = config.HARNESS_SIMPLE_MODES
            config.HARNESS_SIMPLE_MODES = False
            try:
                state = compute_turn_mode_state(
                    msg, ws, ask_mode=False, vision_bridged=False, file_scope_active=False
                )
                report = build_turn_mode_report(msg, state, ask_mode=False)
            finally:
                config.HARNESS_SIMPLE_MODES = prev
            self.assertEqual(report.primary_mode, "ui_feature")
            self.assertEqual(report.max_iterations, 18)
            suffix = turn_ui_feature_suffix(msg, ws)
            self.assertIn("stylesheet", suffix)
            self.assertNotIn("styles.css", suffix)


if __name__ == "__main__":
    unittest.main()