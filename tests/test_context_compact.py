# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from magent import config
from magent.core.context_compact import partition_for_compact, try_llm_compact_context
from magent.core.turn_guidance import CONTEXT_COMPACT_MARKER as COMPACT_MARKER
from magent.core.turn_guidance import is_context_compact_summary
from magent.core.context_manager import estimate_message_chars, trim_context


def _tooly_turn(turn_id: str, payload_size: int) -> list[dict]:
    return [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": turn_id,
                    "type": "function",
                    "function": {"name": "read_file", "arguments": "{}"},
                }
            ],
        },
        {"role": "tool", "tool_call_id": turn_id, "content": "x" * payload_size},
    ]


class ContextCompactPartitionTests(unittest.TestCase):
    def test_partition_skips_when_nothing_to_drop(self) -> None:
        messages = [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "task"},
            *_tooly_turn("a", 100),
        ]
        head, chunk, tail = partition_for_compact(
            messages,
            target_chars=50_000,
            keep_recent_units=2,
            min_units_to_summarize=2,
        )
        self.assertIsNone(tail)

    def test_partition_finds_summarize_chunk(self) -> None:
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "current"}]
        for i in range(5):
            messages.extend(_tooly_turn(f"t{i}", 8000))
        head, chunk, tail = partition_for_compact(
            messages,
            target_chars=12_000,
            keep_recent_units=2,
            min_units_to_summarize=2,
        )
        self.assertTrue(chunk)
        self.assertTrue(tail)
        self.assertEqual(head[0]["role"], "system")
        self.assertIn("current", head[-1]["content"])


class ContextCompactTrimTests(unittest.TestCase):
    def test_mock_compact_runs_before_drop(self) -> None:
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "keep-me"}]
        for i in range(8):
            messages.extend(_tooly_turn(f"u{i}", 12_000))
        compacted = {
            "role": "user",
            "content": f"{COMPACT_MARKER}\n- summarized",
        }

        def stub_compact(msgs, target):
            return (
                [
                    msgs[0],
                    compacted,
                    msgs[1],
                    *msgs[-4:],
                ],
                True,
            )

        out = trim_context(messages, max_chars=25_000, compact=stub_compact)
        contents = [m.get("content") for m in out if m.get("role") == "user"]
        self.assertTrue(any(is_context_compact_summary(c or "") for c in contents))
        self.assertIn("keep-me", contents)


class ContextCompactLlmTests(unittest.TestCase):
    def test_llm_compact_replaces_old_turns(self) -> None:
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "fix preview"}]
        for i in range(6):
            messages.extend(_tooly_turn(f"n{i}", 10_000))
        fake_msg = MagicMock()
        fake_msg.content = "- Edited styles.css\n- Preview still broken"
        prev = config.LLM_CONTEXT_COMPACT_ENABLED
        config.LLM_CONTEXT_COMPACT_ENABLED = True
        try:
            with patch("magent.core.llm_chat.complete_chat", return_value=(fake_msg, None, MagicMock())):
                out, ok = try_llm_compact_context(
                    MagicMock(),
                    "model",
                    messages,
                    target_chars=20_000,
                    last_compact_at=0.0,
                )
            self.assertTrue(ok)
            self.assertTrue(
                any(
                    is_context_compact_summary(m.get("content") or "")
                    for m in out
                    if m.get("role") == "user"
                )
            )
            self.assertLess(estimate_message_chars(out), estimate_message_chars(messages))
        finally:
            config.LLM_CONTEXT_COMPACT_ENABLED = prev


if __name__ == "__main__":
    unittest.main()