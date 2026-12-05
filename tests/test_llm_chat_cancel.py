# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from core.llm_chat import complete_chat


class LlmChatEarlyCancelTests(unittest.TestCase):
    def test_cancel_before_request_returns_progress(self) -> None:
        client = MagicMock()
        message, err, progress = complete_chat(
            client,
            model="test",
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            stream=False,
            should_cancel=lambda: True,
        )
        self.assertIsNone(message)
        self.assertEqual(err, "Cancelled")
        self.assertIsNotNone(progress)
        client.chat.completions.create.assert_not_called()


if __name__ == "__main__":
    unittest.main()