# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""mAgent ends the loop after verification passes: the turn must not fail as an empty reply."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent import config
from magent.config import PermissionMode
from magent.core.execution_loop import AgentSession
from magent.core.verify_loop_guard import verified_done_fallback_summary
from tests.harness.capture_ui import CaptureUI
from tests.harness.fake_llm import make_chat_completion, make_tool_call


def _script(summary: str) -> list:
    """Edit, validate, validate again (redundant → mAgent ends the loop), then summary."""
    return [
        make_chat_completion(
            "",
            [
                make_tool_call(
                    "write_file",
                    {"path": "calc.py", "content": "def add(a, b):\n    return a + b\n"},
                    call_id="c1",
                )
            ],
        ),
        make_chat_completion("", [make_tool_call("validate_syntax", {"path": "calc.py"}, call_id="c2")]),
        make_chat_completion("", [make_tool_call("validate_syntax", {"path": "calc.py"}, call_id="c3")]),
        make_chat_completion(summary),
    ]


@patch.object(config, "BUILTIN_WEB_SMOKE_ENABLED", False)
@patch.object(config, "VERIFY_GATE_ENABLED", False)
@patch.object(config, "READ_BEFORE_EDIT_ENABLED", False)
@patch.object(config, "READ_BEFORE_EDIT_GATE_ON_COMPLETE", False)
@patch.object(config, "TYPECHECK_GATE_ENABLED", False)
@patch.object(config, "EDIT_PREVIEW_ENABLED", False)
@patch.object(config, "ACT_REPORT_GATE_ENABLED", False)
@patch.object(config, "RUNTIME_VERIFY_GATE_ENABLED", False)
@patch("magent.core.execution_loop.lmstudio.llm_detail", return_value=None)
@patch("magent.core.execution_loop.lmstudio.ensure_model_loaded")
@patch("magent.core.execution_loop.lmstudio.reconcile_model_choice", return_value=("fake-model", None))
@patch("magent.core.execution_loop.create_lm_studio_client", return_value=MagicMock())
class VerifiedDoneSummaryTests(unittest.TestCase):
    def _run(self, scripted: list):
        def _next_chat(*_args, **_kwargs):
            return scripted.pop(0) if scripted else make_chat_completion("")

        with patch("magent.core.execution_loop.complete_chat", side_effect=_next_chat) as mock_chat, \
                tempfile.TemporaryDirectory() as td:
            session = AgentSession(
                workspace=Path(td),
                model_id="fake-model",
                permission=PermissionMode.EDIT,
                streaming=False,
            )
            ui = CaptureUI()
            result = session.run_turn("add an add() function to calc.py", ui)
            return result, ui, mock_chat

    def test_model_writes_summary_after_loop_ends(self, *_mocks) -> None:
        result, ui, mock_chat = self._run(_script("What changed: calc.py add(). Verified: syntax."))
        self.assertTrue(result.finished, result.error)
        self.assertIn("calc.py add()", result.assistant_text)
        self.assertTrue(any("writing the summary" in ln for ln in ui.lines))
        # The summary call runs without thinking.
        self.assertIs(mock_chat.call_args.kwargs.get("thinking"), False)

    def test_empty_summary_falls_back_to_magent_report(self, *_mocks) -> None:
        result, _ui, _chat = self._run(_script(""))
        self.assertTrue(result.finished, result.error)
        self.assertIn("verification passed", result.assistant_text)
        self.assertIn("calc.py", result.assistant_text)


class FallbackSummaryTests(unittest.TestCase):
    def test_lists_files_and_caps_long_lists(self) -> None:
        text = verified_done_fallback_summary({f"f{i}.js" for i in range(10)})
        self.assertIn("(+2 more)", text)
        self.assertIn("from mAgent", text)

    def test_no_files(self) -> None:
        self.assertIn("No files changed", verified_done_fallback_summary(set()))


if __name__ == "__main__":
    unittest.main()
