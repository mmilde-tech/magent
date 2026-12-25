# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import inspect
import unittest

from magent.interface.overlay_command_ui import OverlayCollectUI
from magent.interface.terminal_ui import AgentUI
from magent.interface.textual_ui import TextualAgentUI
from magent.interface.ui_protocol import AGENT_UI_METHODS, llm_wait_start_signature_ok
from tests.harness.capture_ui import CaptureUI


class AgentUiContractTests(unittest.TestCase):
    def test_required_methods_on_all_uis(self) -> None:
        for cls in (AgentUI, TextualAgentUI, OverlayCollectUI, CaptureUI):
            for name in AGENT_UI_METHODS:
                self.assertTrue(
                    hasattr(cls, name),
                    f"{cls.__name__} missing {name}",
                )
                self.assertTrue(callable(getattr(cls, name)))

    def test_llm_wait_start_accepts_context_estimate(self) -> None:
        for cls in (AgentUI, TextualAgentUI, OverlayCollectUI, CaptureUI):
            method = getattr(cls, "llm_wait_start")
            self.assertTrue(llm_wait_start_signature_ok(method))
            sig = inspect.signature(method)
            self.assertEqual(
                sig.parameters["context_tokens_est"].default,
                0,
            )


if __name__ == "__main__":
    unittest.main()