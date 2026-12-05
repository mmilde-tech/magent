# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config import PermissionMode
from core.turn_completion import TurnTrustReport
from core.turn_gates import WebSmokeGateCounters, run_web_smoke_gate
from tools.project_verify import VerifyGateReport


class _StubUI:
    def status(self, *_args, **_kwargs) -> None:
        pass

    def activity_note(self, *_args, **_kwargs) -> None:
        pass

    def verify_gate_summary(self, *_args, **_kwargs) -> None:
        pass


class WebSmokeGateTests(unittest.TestCase):
    @patch("core.turn_gates.evaluate_builtin_web_smoke")
    def test_passing_smoke_sets_trust(self, mock_eval) -> None:
        mock_eval.return_value = VerifyGateReport(
            config_path=None,
            title="web smoke",
            hooks_run=["builtin web smoke"],
            passed=True,
        )
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            trust = TurnTrustReport()
            step = run_web_smoke_gate(
                workspace=ws,
                touched_paths={"css/a.css"},
                user_text="/smoke and fix contrast issues found in the browser check",
                client=None,
                model_id="test",
                permission=PermissionMode.EDIT,
                counters=WebSmokeGateCounters(),
                turn_trust=trust,
                ui=_StubUI(),
            )
            self.assertEqual(step.action, "proceed")
            self.assertEqual(trust.web_smoke, "passed")


if __name__ == "__main__":
    unittest.main()