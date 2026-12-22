# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from magent.core.llm_errors import friendly_llm_error
from magent.core.turn_repair import cap_read_file_result, repair_orphan_tool_calls


class TurnRepairTests(unittest.TestCase):
    def test_orphan_tool_call_gets_stub_reply(self) -> None:
        messages = [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "a1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "user", "content": "continue"},
        ]
        out = repair_orphan_tool_calls(messages)
        self.assertEqual(out[1]["role"], "tool")
        self.assertEqual(out[1]["tool_call_id"], "a1")
        payload = json.loads(out[1]["content"])
        self.assertFalse(payload["success"])

    def test_cap_read_file_result(self) -> None:
        big = "x" * 13000
        with patch("magent.core.turn_repair.TOOL_READ_FILE_MAX_CHARS", 12_000):
            capped = cap_read_file_result(
                {"success": True, "path": "a.html", "content": big, "total_lines": 1}
            )
        self.assertTrue(capped["truncated_for_context"])
        self.assertLess(len(capped["content"]), len(big))

    def test_friendly_timeout_message(self) -> None:
        msg = friendly_llm_error("Request timed out.")
        self.assertIsNotNone(msg)
        assert msg is not None
        self.assertIn("MAGENT_LLM_TIMEOUT_SEC", msg)


if __name__ == "__main__":
    unittest.main()