# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""A reply cut off while thinking (no text, no tools) retries before any turn-end gate runs."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent.config import PermissionMode
from magent.core.execution_loop import AgentSession
from magent.core.turn_end_gates import TurnEndGateOutcome
from tests.harness.capture_ui import CaptureUI
from tests.harness.fake_llm import make_chat_completion, make_tool_call


def _cut_off_while_thinking():
    message, err, progress = make_chat_completion("")
    progress.finish_reason = "length"
    return message, err, progress


@patch("magent.core.execution_loop.lmstudio.llm_detail", return_value=None)
@patch("magent.core.execution_loop.lmstudio.ensure_model_loaded")
@patch("magent.core.execution_loop.lmstudio.reconcile_model_choice", return_value=("fake-model", None))
@patch("magent.core.execution_loop.create_lm_studio_client", return_value=MagicMock())
class EmptyReplyBeforeGatesTests(unittest.TestCase):
    def test_truncated_reply_retries_without_running_gates(self, *_mocks) -> None:
        scripted = [
            make_chat_completion(
                "",
                [make_tool_call("write_file", {"path": "calc.py", "content": "x = 1\n"})],
            ),
            _cut_off_while_thinking(),
            make_chat_completion("Done: calc.py created."),
        ]
        gate_calls: list[str] = []

        def _gates(ctx):
            gate_calls.append(ctx.assistant_text)
            return TurnEndGateOutcome()

        def _next_chat(*_args, **_kwargs):
            return scripted.pop(0) if scripted else make_chat_completion("")

        with patch("magent.core.execution_loop.complete_chat", side_effect=_next_chat), \
                patch("magent.core.execution_loop.run_turn_end_gates", side_effect=_gates), \
                tempfile.TemporaryDirectory() as td:
            session = AgentSession(
                workspace=Path(td),
                model_id="fake-model",
                permission=PermissionMode.EDIT,
                streaming=False,
            )
            ui = CaptureUI()
            result = session.run_turn("create calc.py with x = 1", ui)
        self.assertTrue(result.finished, result.error)
        self.assertTrue(any("reasoning hit max_tokens" in ln for ln in ui.lines))
        # Gates ran only on the real final reply, never on the empty cut-off one.
        self.assertEqual(gate_calls, ["Done: calc.py created."])


if __name__ == "__main__":
    unittest.main()
