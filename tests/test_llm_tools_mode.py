# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest

from magent import config
from magent.core.llm_tools_mode import prepare_chat_tools


class LlmToolsModeTests(unittest.TestCase):
    def test_strict_off_by_default(self) -> None:
        tools = [{"type": "function", "function": {"name": "read_file", "parameters": {}}}]
        out = prepare_chat_tools(tools)
        assert out is not None
        self.assertNotIn("strict", out[0]["function"])

    def test_strict_when_experimental(self) -> None:
        prev = config.LLM_JSON_TOOLS_EXPERIMENTAL
        config.LLM_JSON_TOOLS_EXPERIMENTAL = True
        try:
            tools = [{"type": "function", "function": {"name": "read_file", "parameters": {}}}]
            out = prepare_chat_tools(tools)
            assert out is not None
            self.assertTrue(out[0]["function"].get("strict"))
        finally:
            config.LLM_JSON_TOOLS_EXPERIMENTAL = prev


if __name__ == "__main__":
    unittest.main()