# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""UI protocol contract for external bridge adapters (Desktop BridgeAgentUI)."""

from __future__ import annotations

import inspect
import unittest

from interface.ui_protocol import AGENT_UI_METHODS, llm_wait_start_signature_ok
from tests.harness.capture_ui import CaptureUI


class FakeBridgeAgentUI(CaptureUI):
    """Minimal stand-in for magent_desktop_bridge.bridge_ui.BridgeAgentUI."""


class BridgeUiContractTests(unittest.TestCase):
    def test_fake_bridge_ui_matches_protocol(self) -> None:
        for name in AGENT_UI_METHODS:
            self.assertTrue(hasattr(FakeBridgeAgentUI, name))
            self.assertTrue(callable(getattr(FakeBridgeAgentUI, name)))

    def test_desktop_bridge_ui_matches_protocol(self) -> None:
        try:
            from magent_desktop_bridge.bridge_ui import BridgeAgentUI
        except ImportError:
            self.skipTest("magent_desktop_bridge not on PYTHONPATH (Desktop dev install)")
        for name in AGENT_UI_METHODS:
            self.assertTrue(hasattr(BridgeAgentUI, name), name)
            self.assertTrue(callable(getattr(BridgeAgentUI, name)), name)

    def test_llm_wait_start_signature(self) -> None:
        for cls_name, cls in (
            ("FakeBridgeAgentUI", FakeBridgeAgentUI),
        ):
            with self.subTest(cls=cls_name):
                method = getattr(cls, "llm_wait_start")
                self.assertTrue(llm_wait_start_signature_ok(method))
                sig = inspect.signature(method)
                self.assertEqual(sig.parameters["context_tokens_est"].default, 0)
        try:
            from magent_desktop_bridge.bridge_ui import BridgeAgentUI
        except ImportError:
            return
        method = getattr(BridgeAgentUI, "llm_wait_start")
        self.assertTrue(llm_wait_start_signature_ok(method))


if __name__ == "__main__":
    unittest.main()