# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest

from magent.core.tool_registry import openai_tool_schemas
from magent.core.turn_completion import TurnTrustReport
from magent.core.turn_gates import GateStepResult, WebSmokeGateCounters, run_web_smoke_gate
from unittest.mock import MagicMock

from magent import config


class ToolSmokeScopeTests(unittest.TestCase):
    def test_edit_tools_omit_smoke_when_not_requested(self) -> None:
        names = {
            s["function"]["name"]
            for s in openai_tool_schemas(ask_only=False, include_web_smoke=False)
        }
        self.assertNotIn("run_web_smoke", names)
        self.assertIn("edit_file", names)

    def test_edit_tools_keep_smoke_when_requested(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            names = {
                s["function"]["name"]
                for s in openai_tool_schemas(
                    ask_only=False,
                    include_web_smoke=True,
                    workspace=ws,
                )
            }
        self.assertIn("run_web_smoke", names)

    def test_scoped_turn_skips_web_smoke_gate(self) -> None:
        ui = MagicMock()
        turn_trust = TurnTrustReport()
        step = run_web_smoke_gate(
            workspace=config.APP_DIR,
            touched_paths={"index.html"},
            user_text="fix the empty hero sections from my screenshot",
            client=MagicMock(),
            model_id="test",
            permission=config.PermissionMode.EDIT,
            counters=WebSmokeGateCounters(),
            turn_trust=turn_trust,
            ui=ui,
        )
        self.assertIsInstance(step, GateStepResult)
        self.assertEqual(step.action, "proceed")
        self.assertEqual(turn_trust.web_smoke, "skipped")

    def test_scoped_chart_id_skips_web_smoke_gate(self) -> None:
        ui = MagicMock()
        turn_trust = TurnTrustReport()
        step = run_web_smoke_gate(
            workspace=config.APP_DIR,
            touched_paths={"index.html", "js/app.js"},
            user_text="fix the two empty #lossChart",
            client=MagicMock(),
            model_id="test",
            permission=config.PermissionMode.EDIT,
            counters=WebSmokeGateCounters(),
            turn_trust=turn_trust,
            ui=ui,
        )
        self.assertEqual(step.action, "proceed")
        self.assertEqual(turn_trust.web_smoke, "skipped")


if __name__ == "__main__":
    unittest.main()