# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest

from openai.types.chat import ChatCompletionMessage
from openai.types.chat.chat_completion_message_tool_call import (
    ChatCompletionMessageToolCall,
    Function,
)

from magent.core.tool_call_heal import heal_message_tool_calls, still_needs_structured_retry
from magent.core.tool_call_parse import tool_calls_need_structured_retry

_SCHEMAS = [
    {"type": "function", "function": {"name": "list_directory"}},
    {"type": "function", "function": {"name": "create_directory"}},
    {"type": "function", "function": {"name": "read_file"}},
    {"type": "function", "function": {"name": "write_file"}},
    {"type": "function", "function": {"name": "update_plan"}},
]


class ToolCallHealTests(unittest.TestCase):
    def test_list_directory_default_path(self) -> None:
        msg = ChatCompletionMessage(
            role="assistant",
            content="",
            tool_calls=[
                ChatCompletionMessageToolCall(
                    id="1",
                    type="function",
                    function=Function(name="list_directory", arguments="{}"),
                )
            ],
        )
        healed, ok, _ = heal_message_tool_calls(msg, _SCHEMAS)
        self.assertTrue(ok)
        args = healed.tool_calls[0].function.arguments
        self.assertIn(".", args)
        self.assertFalse(still_needs_structured_retry(healed))
        self.assertFalse(tool_calls_need_structured_retry(healed, _SCHEMAS))

    def test_directory_alias_for_create(self) -> None:
        msg = ChatCompletionMessage(
            role="assistant",
            content="",
            tool_calls=[
                ChatCompletionMessageToolCall(
                    id="2",
                    type="function",
                    function=Function(
                        name="create_directory",
                        arguments='{"directory": "src/utils"}',
                    ),
                )
            ],
        )
        healed, ok, _ = heal_message_tool_calls(msg, _SCHEMAS)
        self.assertTrue(ok)
        self.assertIn("src/utils", healed.tool_calls[0].function.arguments)
        self.assertFalse(still_needs_structured_retry(healed))

    def test_write_file_skips_content_alias_when_ambiguous(self) -> None:
        msg = ChatCompletionMessage(
            role="assistant",
            content="",
            tool_calls=[
                ChatCompletionMessageToolCall(
                    id="5",
                    type="function",
                    function=Function(
                        name="write_file",
                        arguments='{"path": "out.txt", "body": "a", "data": "b"}',
                    ),
                )
            ],
        )
        healed, ok, _ = heal_message_tool_calls(msg, _SCHEMAS)
        self.assertFalse(ok)
        args = healed.tool_calls[0].function.arguments
        self.assertNotIn('"content"', args)

    def test_write_file_body_alias_to_content(self) -> None:
        msg = ChatCompletionMessage(
            role="assistant",
            content="",
            tool_calls=[
                ChatCompletionMessageToolCall(
                    id="4",
                    type="function",
                    function=Function(
                        name="write_file",
                        arguments='{"path": "out.txt", "body": "hello"}',
                    ),
                )
            ],
        )
        healed, ok, _ = heal_message_tool_calls(msg, _SCHEMAS)
        self.assertTrue(ok)
        self.assertIn("hello", healed.tool_calls[0].function.arguments)
        self.assertNotIn("body", healed.tool_calls[0].function.arguments)

    def test_update_plan_content_maps_to_text(self) -> None:
        msg = ChatCompletionMessage(
            role="assistant",
            content="",
            tool_calls=[
                ChatCompletionMessageToolCall(
                    id="6",
                    type="function",
                    function=Function(
                        name="update_plan",
                        arguments='{"action": "set", "content": "- [ ] UI"}',
                    ),
                )
            ],
        )
        healed, ok, _ = heal_message_tool_calls(msg, _SCHEMAS)
        self.assertTrue(ok)
        args = healed.tool_calls[0].function.arguments
        self.assertIn("UI", args)
        self.assertIn('"text"', args)

    def test_still_retry_when_path_missing(self) -> None:
        msg = ChatCompletionMessage(
            role="assistant",
            content="",
            tool_calls=[
                ChatCompletionMessageToolCall(
                    id="3",
                    type="function",
                    function=Function(name="read_file", arguments="{}"),
                )
            ],
        )
        _, ok, _ = heal_message_tool_calls(msg, _SCHEMAS)
        self.assertFalse(ok)
        self.assertTrue(tool_calls_need_structured_retry(msg, _SCHEMAS))


def _schema(name: str, *props: str) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "parameters": {"type": "object", "properties": {p: {"type": "string"} for p in props}},
        },
    }


_FULL_SCHEMAS = [
    _schema("edit_file", "path", "old_string", "new_string", "end_string"),
    _schema("rename_file", "old_path", "new_path"),
    _schema("find_references", "symbol", "path"),
    _schema("figma_set", "property", "value"),
    _schema("mcp__notes__post", "file", "text", "q", "body"),
]


def _heal_args(name: str, arguments: str) -> dict:
    import json

    msg = ChatCompletionMessage(
        role="assistant",
        content="",
        tool_calls=[
            ChatCompletionMessageToolCall(
                id="x", type="function", function=Function(name=name, arguments=arguments)
            )
        ],
    )
    healed, _ok, _ = heal_message_tool_calls(msg, _FULL_SCHEMAS)
    return json.loads(healed.tool_calls[0].function.arguments)


class SchemaScopedAliasTests(unittest.TestCase):
    def test_edit_file_old_new_map_to_strings(self) -> None:
        args = _heal_args("edit_file", '{"path": "a.py", "old": "x", "new": "y"}')
        self.assertEqual(args, {"path": "a.py", "old_string": "x", "new_string": "y"})

    def test_rename_file_old_new_still_map_to_paths(self) -> None:
        args = _heal_args("rename_file", '{"from": "a.py", "to": "b.py"}')
        self.assertEqual(args, {"old_path": "a.py", "new_path": "b.py"})

    def test_find_references_missing_symbol_stays_missing(self) -> None:
        args = _heal_args("find_references", "{}")
        self.assertNotIn("symbol", args)

    def test_declared_argument_is_never_renamed(self) -> None:
        args = _heal_args("figma_set", '{"property": "fill", "value": "#fff"}')
        self.assertEqual(args, {"property": "fill", "value": "#fff"})

    def test_mcp_arguments_untouched(self) -> None:
        raw = '{"file": "n.md", "text": "hi", "q": "z", "body": "b"}'
        args = _heal_args("mcp__notes__post", raw)
        self.assertEqual(args, {"file": "n.md", "text": "hi", "q": "z", "body": "b"})


if __name__ == "__main__":
    unittest.main()