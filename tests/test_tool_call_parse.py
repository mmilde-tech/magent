# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest

from openai.types.chat import ChatCompletionMessage

from magent.core.tool_call_parse import (
    enrich_message_tool_calls,
    extract_tool_calls_from_text,
    tool_calls_need_structured_retry,
)
from magent.core.tool_args_required import missing_required_tool_args, required_args_error
from openai.types.chat.chat_completion_message_tool_call import (
    ChatCompletionMessageToolCall,
    Function,
)

_SCHEMAS = [
  {
    "type": "function",
    "function": {"name": "read_file", "parameters": {"type": "object"}},
  }
]


class ToolCallParseTests(unittest.TestCase):
    def test_hermes_block(self) -> None:
        text = (
            'Sure.\n<tool_call>{"name": "read_file", '
            '"arguments": {"path": "index.html"}}</tool_call>'
        )
        calls = extract_tool_calls_from_text(text, allowed_names={"read_file"})
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["name"], "read_file")

    def test_enrich_message(self) -> None:
        msg = ChatCompletionMessage(role="assistant", content='[{"name":"read_file","arguments":{"path":"a.css"}}]')
        out = enrich_message_tool_calls(msg, _SCHEMAS)
        self.assertTrue(out.tool_calls)
        self.assertEqual(out.tool_calls[0].function.name, "read_file")

    def test_required_args_gate(self) -> None:
        self.assertEqual(missing_required_tool_args("read_file", {}), ["path"])
        self.assertEqual(missing_required_tool_args("read_file", {"path": "x"}), [])
        self.assertEqual(
            missing_required_tool_args("write_file", {"path": "a.html"}), ["content"]
        )
        err = required_args_error("write_file", ["content"])
        self.assertIn("edit_file", err)
        self.assertNotIn("read_file/list_directory before edit", err)

    def test_structured_retry_on_empty_path(self) -> None:
        msg = ChatCompletionMessage(
            role="assistant",
            content="",
            tool_calls=[
                ChatCompletionMessageToolCall(
                    id="c1",
                    type="function",
                    function=Function(name="read_file", arguments="{}"),
                )
            ],
        )
        self.assertTrue(tool_calls_need_structured_retry(msg, _SCHEMAS))


if __name__ == "__main__":
    unittest.main()