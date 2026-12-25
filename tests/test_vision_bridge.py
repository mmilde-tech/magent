# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest
from unittest.mock import patch

from magent.core.vision_bridge import resolve_vision_model_id, vision_bridge_configured


class VisionBridgeTests(unittest.TestCase):
    @patch("magent.core.vision_bridge.config.VISION_MODEL_ID", "qwen2.5-vl-3b")
    def test_explicit_vision_model(self) -> None:
        self.assertTrue(vision_bridge_configured())
        self.assertEqual(resolve_vision_model_id("qwen3-coder-30b"), "qwen2.5-vl-3b")

    @patch("magent.core.vision_bridge.config.VISION_MODEL_ID", "")
    @patch("magent.core.vision_bridge.config.VISION_LLAMA_ENABLED", False)
    @patch("magent.core.vision_bridge.lmstudio.llm_detail", return_value=None)
    def test_no_vision_for_coder_only(self, _mock: object) -> None:
        self.assertFalse(vision_bridge_configured())
        self.assertIsNone(resolve_vision_model_id("qwen3-coder-30b-a3b"))

    @patch("magent.core.vision_bridge.config.VISION_MODEL_ID", "")
    @patch("magent.core.vision_bridge.config.VISION_LLAMA_ENABLED", True)
    def test_vision_llama_env_only(self) -> None:
        self.assertTrue(vision_bridge_configured())


if __name__ == "__main__":
    unittest.main()