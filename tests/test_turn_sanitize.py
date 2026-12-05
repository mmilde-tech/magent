# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import json
import unittest

from core.turn_repair import sanitize_tool_history


class SanitizeToolHistoryTests(unittest.TestCase):
    def test_invalid_arguments_collapsed(self) -> None:
        huge = json.dumps(
            {"path": "x.txt", "content": "x" * 30_000, "_invalid_arguments": True}
        )
        messages = [
            {"role": "user", "content": "hi"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "write_file", "arguments": huge},
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "c1",
                "content": '{"success": false, "error": "Invalid tool arguments JSON"}',
            },
        ]
        out = sanitize_tool_history(messages)
        args = out[1]["tool_calls"][0]["function"]["arguments"]
        self.assertLess(len(args), 500)
        self.assertIn("_dropped", args)

    def test_successful_huge_write_preserved(self) -> None:
        huge = json.dumps({"path": "ok.txt", "content": "y" * 30_000})
        messages = [
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "c2",
                        "type": "function",
                        "function": {"name": "write_file", "arguments": huge},
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "c2",
                "content": '{"success": true}',
            },
        ]
        out = sanitize_tool_history(messages)
        self.assertEqual(
            out[0]["tool_calls"][0]["function"]["arguments"],
            huge,
        )


if __name__ == "__main__":
    unittest.main()