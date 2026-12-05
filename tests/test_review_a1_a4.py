# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
from __future__ import annotations

import unittest

from core.lmstudio import LlmInfo


class ReviewQuickFixesTests(unittest.TestCase):
    def test_model_sync_uses_string_id(self) -> None:
        m = LlmInfo(id="qwen-test", loaded=True, kind="llm", capabilities=())
        self.assertEqual(m.id, "qwen-test")
        self.assertNotIsInstance(m, str)

    def test_overlay_help_markup_balanced(self) -> None:
        from interface.overlay_command_ui import OverlayCollectUI

        ui = OverlayCollectUI()
        # Must not raise rich.errors.MarkupError
        ui.help_text()