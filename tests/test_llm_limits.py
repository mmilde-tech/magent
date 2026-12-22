# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest
from unittest.mock import patch

from magent.core.llm_limits import effective_context_char_limit, effective_llm_max_tokens


class LlmLimitsTests(unittest.TestCase):
    @patch("magent.core.llm_limits.loaded_context_tokens", return_value=8192)
    def test_small_ctx_caps_tokens(self, _mock: object) -> None:
        self.assertLessEqual(effective_llm_max_tokens("qwen/test"), 2048)

    @patch("magent.core.llm_limits.loaded_context_tokens", return_value=8192)
    def test_char_limit_uses_loaded_ctx(self, _mock: object) -> None:
        self.assertLess(effective_context_char_limit("qwen/test"), 120_000)

    @patch("magent.core.llm_limits.LLAMA_SERVER_ENABLED", True)
    @patch("magent.core.llm_limits.loaded_context_tokens", return_value=24576)
    def test_large_llama_ctx_gets_wide_prompt_budget(self, _mock: object) -> None:
        limit_chars = effective_context_char_limit("qwen/test")
        budget_tok = limit_chars // 4
        self.assertGreaterEqual(budget_tok, 17_000)


if __name__ == "__main__":
    unittest.main()