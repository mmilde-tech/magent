# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest

from magent import config
from magent.core.structured_tool_policy import (
    StructuredToolTurnState,
    retry_failure_nudge,
    should_run_structured_retry,
)
from magent.core.tool_grammar import grammar_available, grammar_byte_size, load_tool_grammar
from openai.types.chat import ChatCompletionMessage
from openai.types.chat.chat_completion_message_tool_call import (
    ChatCompletionMessageToolCall,
    Function,
)

_SCHEMAS = [{"type": "function", "function": {"name": "read_file"}}]


class StructuredToolPolicyTests(unittest.TestCase):
    def test_retry_budget(self) -> None:
        old = config.LLAMA_STRUCTURED_RETRY_MAX_PER_TURN
        old_lvl = config.LLAMA_STRUCTURED_TOOLS
        try:
            config.LLAMA_STRUCTURED_RETRY_MAX_PER_TURN = 1
            config.LLAMA_STRUCTURED_TOOLS = 2
            config.LLAMA_SERVER_ENABLED = True
            state = StructuredToolTurnState()
            msg = ChatCompletionMessage(
                role="assistant",
                content="",
                tool_calls=[
                    ChatCompletionMessageToolCall(
                        id="x",
                        type="function",
                        function=Function(name="read_file", arguments="{}"),
                    )
                ],
            )
            self.assertTrue(should_run_structured_retry(msg, _SCHEMAS, state))
            state.retries_used = 1
            self.assertFalse(should_run_structured_retry(msg, _SCHEMAS, state))
        finally:
            config.LLAMA_STRUCTURED_RETRY_MAX_PER_TURN = old
            config.LLAMA_STRUCTURED_TOOLS = old_lvl

    def test_failure_nudge_mentions_budget(self) -> None:
        text = retry_failure_nudge(problem="read_file: missing path", error=None, retries_left=0)
        self.assertIn("budget", text.lower())

    def test_grammar_file_loads(self) -> None:
        import magent.core.tool_grammar as tg

        tg._cached = None
        g = load_tool_grammar()
        self.assertIsNotNone(g)
        self.assertTrue(grammar_available())
        self.assertGreater(grammar_byte_size(), 500)
        self.assertIn("edit_file", g or "")
        self.assertIn("apply_patch", g or "")
        self.assertIn("copy_file", g or "")


if __name__ == "__main__":
    unittest.main()