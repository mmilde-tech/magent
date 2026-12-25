# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

import unittest
from unittest.mock import patch

from magent.core.context_meter import context_memory_meter_markup, snapshot_context_memory
from magent.core.turn_guidance import CONTEXT_COMPACT_MARKER


class ContextMeterTests(unittest.TestCase):
    def test_empty_messages_low_fill(self) -> None:
        snap = snapshot_context_memory([], model_id=None)
        self.assertLess(snap.ratio, 0.05)
        self.assertEqual(snap.band, "low")

    def test_large_history_high_band(self) -> None:
        big = [{"role": "user", "content": "x" * 105_000}]
        with patch("magent.core.llm_limits.CONTEXT_LIMIT_CHARS", 120_000):
            snap = snapshot_context_memory(big, model_id=None)
        self.assertGreaterEqual(snap.ratio, 0.85)
        self.assertIn(snap.band, ("high", "full"))

    def test_compact_summary_flag(self) -> None:
        msgs = [{"role": "user", "content": f"{CONTEXT_COMPACT_MARKER}\nolder turns…"}]
        snap = snapshot_context_memory(msgs, model_id=None)
        self.assertTrue(snap.has_compact_summary)

    def test_last_prompt_raised_fill_ratio(self) -> None:
        msgs = [{"role": "user", "content": "small"}]
        base = snapshot_context_memory(msgs, model_id=None)
        heavy = snapshot_context_memory(msgs, model_id=None, prompt_token_est=20_000)
        self.assertGreater(heavy.percent, base.percent)

    def test_markup_contains_bar(self) -> None:
        snap = snapshot_context_memory(
            [{"role": "user", "content": "hello"}],
            model_id=None,
        )
        text = context_memory_meter_markup(snap)
        self.assertIn("Session memory", text)
        self.assertTrue("▰" in text or "▱" in text)


if __name__ == "__main__":
    unittest.main()