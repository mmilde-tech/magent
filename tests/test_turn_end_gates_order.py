# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Turn-end gates stop at the first retry: later gates must not spend unseen retries."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from magent.core import turn_end_gates as teg
from magent.core.turn_gates import GateStepResult

_PROCEED = GateStepResult("proceed")

_LATER_GATES = (
    "run_web_smoke_gate",
    "run_runtime_verify_gate",
    "run_browser_proof_gate",
    "run_test_regression_gate",
    "run_verify_gate",
    "run_read_before_edit_gate",
    "run_delivery_gate",
    "run_work_claim_gate",
    "run_target_file_gate",
)


class TurnEndGateOrderTests(unittest.TestCase):
    def _run(self, *, syntax: GateStepResult, typecheck: GateStepResult = _PROCEED):
        mocks = {name: MagicMock(return_value=_PROCEED) for name in _LATER_GATES}
        with patch.multiple(teg, **mocks), \
                patch.object(teg, "run_syntax_gate", return_value=syntax), \
                patch.object(teg, "run_undefined_names_gate", return_value=_PROCEED), \
                patch.object(teg, "run_typecheck_gate", return_value=typecheck), \
                patch.object(teg, "files_before", return_value={}), \
                patch.object(
                    teg, "emit_gate_retry", side_effect=lambda step, *_a: step.action == "retry"
                ) as emit, \
                patch.object(teg.config, "ACT_REPORT_GATE_ENABLED", False):
            out = teg.run_turn_end_gates(MagicMock())
        return out, mocks, emit

    def test_syntax_retry_skips_later_gates(self) -> None:
        out, mocks, emit = self._run(syntax=GateStepResult("retry", nudge="fix syntax"))
        self.assertTrue(out.continue_loop)
        self.assertEqual(emit.call_args.args[0].nudge, "fix syntax")
        for mock in mocks.values():
            mock.assert_not_called()

    def test_typecheck_retry_skips_browser_and_tests(self) -> None:
        out, mocks, _emit = self._run(
            syntax=_PROCEED, typecheck=GateStepResult("retry", nudge="fix types")
        )
        self.assertTrue(out.continue_loop)
        mocks["run_runtime_verify_gate"].assert_not_called()
        mocks["run_test_regression_gate"].assert_not_called()

    def test_all_proceed_runs_every_gate(self) -> None:
        out, mocks, emit = self._run(syntax=_PROCEED)
        self.assertFalse(out.continue_loop)
        self.assertIsNone(out.fail_error)
        self.assertFalse(any(c.args[0].action == "retry" for c in emit.call_args_list))
        for mock in mocks.values():
            mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
