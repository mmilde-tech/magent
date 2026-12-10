# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import json
import unittest

from core.context_manager import (
    estimate_message_chars,
    message_char_budget,
    repair_tool_arguments,
    trim_context,
)


class ContextManagerTests(unittest.TestCase):
    def test_keeps_system_and_recent(self) -> None:
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": "a1"},
            {"role": "tool", "content": "t1" * 5000},
            {"role": "user", "content": "u2"},
        ]
        out = trim_context(messages, max_chars=2000)
        self.assertEqual(out[0]["role"], "system")
        self.assertTrue(any(m.get("content") == "u2" for m in out))

    def test_pins_latest_user_message_when_trimming(self) -> None:
        """P0-1: long multi-turn sessions must keep the current user task, not the first."""
        messages = [{"role": "system", "content": "sys"}]
        for turn in ("task-one", "task-two", "task-three-fix-cards"):
            messages.append({"role": "user", "content": turn})
            for i in range(6):
                messages.append(
                    {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": f"{turn}-{i}",
                                "type": "function",
                                "function": {"name": "read_file", "arguments": "{}"},
                            }
                        ],
                    }
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": f"{turn}-{i}",
                        "content": "payload " * 400,
                    }
                )
        out = trim_context(messages, max_chars=12_000)
        user_contents = [m["content"] for m in out if m.get("role") == "user"]
        self.assertIn("task-three-fix-cards", user_contents)
        self.assertNotIn("task-one", user_contents)

    def test_shrinks_tool_before_drop(self) -> None:
        big = "x" * 50_000
        messages = [
            {"role": "system", "content": "s"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]},
            {"role": "tool", "content": big},
            {"role": "user", "content": "latest"},
        ]
        before = estimate_message_chars(messages)
        out = trim_context(messages, max_chars=8000)
        after = estimate_message_chars(out)
        self.assertLess(after, before)
        self.assertIn("latest", out[-1]["content"])

    def test_shrinks_stale_tool_call_arguments(self) -> None:
        huge = json.dumps({"old_string": "A" * 8000, "new_string": "B" * 8000})
        messages = [
            {"role": "system", "content": "s"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "old",
                        "type": "function",
                        "function": {"name": "edit_file", "arguments": huge},
                    }
                ],
            },
            {"role": "tool", "content": "ok1" * 2000},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "mid",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "content": "ok2"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "new",
                        "type": "function",
                        "function": {"name": "edit_file", "arguments": huge},
                    }
                ],
            },
            {"role": "tool", "content": "ok3"},
            {"role": "user", "content": "latest"},
        ]
        self.assertEqual(trim_context(messages, max_chars=500_000)[1], messages[1])
        out = trim_context(messages, max_chars=35_000)
        old_args = out[1]["tool_calls"][0]["function"]["arguments"]
        new_args = out[5]["tool_calls"][0]["function"]["arguments"]
        self.assertLess(len(old_args), len(huge))
        self.assertEqual(len(new_args), len(huge))
        parsed = json.loads(old_args)
        self.assertIsInstance(parsed, dict)
        self.assertTrue(all(ord(ch) >= 32 for ch in old_args))
        self.assertEqual(out[-1]["content"], "latest")

    def test_salvage_path_from_truncated_tool_json(self) -> None:
        broken = '{"path": "styles.css", "old_string": "body {'
        fixed = repair_tool_arguments(broken)
        self.assertEqual(json.loads(fixed)["path"], "styles.css")

    def test_raw_newline_inside_tool_arguments_is_repaired(self) -> None:
        broken = '{"path": "styles.css", "old_string": "line1\nline2"}'
        with self.assertRaises(json.JSONDecodeError):
            json.loads(broken)
        messages = [
            {"role": "system", "content": "s"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "type": "function",
                        "function": {"name": "edit_file", "arguments": broken},
                    }
                ],
            },
            {"role": "tool", "content": "ok"},
            {"role": "user", "content": "latest"},
        ]
        out = trim_context(messages, max_chars=500_000)
        fixed = out[1]["tool_calls"][0]["function"]["arguments"]
        self.assertNotIn("\n", fixed)
        self.assertEqual(json.loads(fixed)["old_string"], "line1\nline2")

    def test_pretty_json_whitespace_is_left_alone(self) -> None:
        pretty = '{\n  "path": "index.html"\n}'
        self.assertEqual(repair_tool_arguments(pretty), pretty)

    def test_json_tool_result_stays_parseable_when_shrunk(self) -> None:
        payload = json.dumps({"path": "index.html", "content": "A" * 20_000})
        messages = [
            {"role": "system", "content": "s"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "old",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "content": payload},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "mid",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "content": "ok2"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "new",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "content": "ok3"},
            {"role": "user", "content": "latest"},
        ]
        out = trim_context(messages, max_chars=20_000)
        shrunk = out[2]["content"]
        self.assertLess(len(shrunk), len(payload))
        parsed = json.loads(shrunk)
        self.assertEqual(parsed.get("path"), "index.html")
        self.assertTrue(all(ord(ch) >= 32 for ch in shrunk))

    def test_trim_cuts_below_limit_so_next_steps_only_append(self) -> None:
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
        for i in range(12):
            messages.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"id": f"c{i}", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}
                    ],
                }
            )
            messages.append({"role": "tool", "tool_call_id": f"c{i}", "content": "r" * 1000})
        out = trim_context(messages, max_chars=10_000)
        self.assertLessEqual(estimate_message_chars(out), 6_500)
        grown = out + [{"role": "assistant", "content": "next step"}]
        self.assertEqual(trim_context(grown, max_chars=10_000)[: len(out)], out)

    def test_drop_removes_full_multi_tool_group(self) -> None:
        """P0-2: trimming must not leave orphan tool messages before the assistant."""
        messages = [
            {"role": "system", "content": "s"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "a", "type": "function", "function": {"name": "x", "arguments": "{}"}},
                    {"id": "b", "type": "function", "function": {"name": "y", "arguments": "{}"}},
                    {"id": "c", "type": "function", "function": {"name": "z", "arguments": "{}"}},
                ],
            },
            {"role": "tool", "tool_call_id": "a", "content": "r1" * 800},
            {"role": "tool", "tool_call_id": "b", "content": "r2" * 800},
            {"role": "tool", "tool_call_id": "c", "content": "r3" * 800},
            {"role": "user", "content": "current-task"},
        ]
        out = trim_context(messages, max_chars=400)
        first_non_system = next(m for m in out if m.get("role") != "system")
        self.assertNotEqual(first_non_system.get("role"), "tool")
        self.assertTrue(any(m.get("content") == "current-task" for m in out))

    def test_message_char_budget_reserves_tool_schemas(self) -> None:
        base = message_char_budget(None, max_chars=100_000)
        tools = [{"type": "function", "function": {"name": "read_file", "description": "x" * 5000}}]
        with_tools = message_char_budget(None, max_chars=100_000, tool_schemas=tools)
        self.assertLess(with_tools, base)

    def test_trim_triggers_earlier_with_tool_schema_reserve(self) -> None:
        tools = [{"type": "function", "function": {"name": "t", "description": "d" * 8000}}]
        limit = 30_000
        messages = [{"role": "system", "content": "s"}]
        for i in range(8):
            messages.append({"role": "user", "content": f"old-{i}"})
            messages.append({"role": "assistant", "content": "a" * 2500})
        messages.append({"role": "user", "content": "current-task"})
        before = estimate_message_chars(messages)
        trimmed = trim_context(messages, max_chars=limit, tool_schemas=tools)
        self.assertLess(estimate_message_chars(trimmed), before)
        self.assertTrue(any(m.get("content") == "current-task" for m in trimmed))

    def test_tool_pair_removed_together_when_needed(self) -> None:
        messages = [
            {"role": "system", "content": "s"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "x", "arguments": "{}"}}]},
            {"role": "tool", "content": "old"},
            {"role": "user", "content": "keep"},
        ]
        out = trim_context(messages, max_chars=80)
        self.assertEqual(out[-1]["content"], "keep")


if __name__ == "__main__":
    unittest.main()