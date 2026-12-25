# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent import config
from magent.config import PermissionMode
from magent.core.execution_loop import AgentSession
from tests.harness.capture_ui import CaptureUI
from tests.harness.fake_llm import make_chat_completion, make_tool_call


class FakeLlmDeliveryLoopTests(unittest.TestCase):
    @patch.object(config, "BUILTIN_WEB_SMOKE_ENABLED", False)
    @patch.object(config, "VERIFY_GATE_ENABLED", False)
    @patch.object(config, "READ_BEFORE_EDIT_ENABLED", False)
    @patch.object(config, "READ_BEFORE_EDIT_GATE_ON_COMPLETE", False)
    @patch.object(config, "TYPECHECK_GATE_ENABLED", False)
    @patch.object(config, "EDIT_PREVIEW_ENABLED", False)
    @patch.object(config, "ACT_REPORT_GATE_ENABLED", False)
    @patch.object(config, "RUNTIME_VERIFY_GATE_ENABLED", False)
    @patch("magent.core.execution_loop.complete_chat")
    @patch("magent.core.execution_loop.lmstudio.llm_detail", return_value=None)
    @patch("magent.core.execution_loop.lmstudio.ensure_model_loaded")
    @patch(
        "magent.core.execution_loop.lmstudio.reconcile_model_choice",
        return_value=("fake-model", None),
    )
    @patch("magent.core.execution_loop.create_lm_studio_client", return_value=MagicMock())
    def test_delivery_gate_retries_then_completes(
        self,
        _client,
        _reconcile,
        _ensure,
        _detail,
        mock_chat,
    ) -> None:
        scripted = [
            make_chat_completion(
                "Updating styles.",
                [
                    make_tool_call(
                        "write_file",
                        {
                            "path": "css/styles.css",
                            "content": "body { margin: 0; }\n",
                        },
                        call_id="c1",
                    )
                ],
            ),
            make_chat_completion("Done with CSS."),
            make_chat_completion(
                "Fixing index.",
                [
                    make_tool_call(
                        "write_file",
                        {
                            "path": "index.html",
                            "content": (
                                "<html><body>"
                                "<div class='card'></div>"
                                "<div class='card'></div></body></html>"
                            ),
                        },
                        call_id="c2",
                    )
                ],
            ),
            make_chat_completion("Page updated."),
        ]

        def _next_chat(*_args, **_kwargs):
            if scripted:
                return scripted.pop(0)
            return make_chat_completion("Done.")

        mock_chat.side_effect = _next_chat
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(
                "<html><body><div class='card'></div></body></html>",
                encoding="utf-8",
            )
            (ws / "css").mkdir(parents=True, exist_ok=True)
            (ws / "css/styles.css").write_text("body {}", encoding="utf-8")
            session = AgentSession(
                workspace=ws,
                model_id="fake-model",
                permission=PermissionMode.EDIT,
                streaming=False,
            )
            ui = CaptureUI()
            result = session.run_turn("add another card to the page", ui)
            self.assertTrue(result.finished, result.error)
            self.assertGreaterEqual(mock_chat.call_count, 3)
            self.assertTrue(any("gate" in ln.lower() for ln in ui.lines))


if __name__ == "__main__":
    unittest.main()