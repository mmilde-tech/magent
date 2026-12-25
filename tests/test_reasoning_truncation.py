# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from magent.core.execution_loop import reply_truncated_while_thinking
from magent.core.llm_chat import complete_chat
from magent.core.llm_stream_stats import StreamProgress


def _response(finish_reason: str) -> SimpleNamespace:
    msg = SimpleNamespace(content="", tool_calls=None)
    choice = SimpleNamespace(message=msg, finish_reason=finish_reason)
    return SimpleNamespace(choices=[choice], usage=None)


class ReasoningTruncationTests(unittest.TestCase):
    def test_length_finish_is_truncation(self) -> None:
        self.assertTrue(reply_truncated_while_thinking(StreamProgress(finish_reason="length")))
        self.assertFalse(reply_truncated_while_thinking(StreamProgress(finish_reason="stop")))
        self.assertFalse(reply_truncated_while_thinking(StreamProgress()))

    def test_non_stream_records_finish_reason(self) -> None:
        client = MagicMock()
        client.chat.completions.create.return_value = _response("length")
        _msg, err, progress = complete_chat(
            client,
            model="m",
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            stream=False,
        )
        self.assertIsNone(err)
        self.assertEqual(progress.finish_reason, "length")

    def test_thinking_false_sets_chat_template_kwargs(self) -> None:
        client = MagicMock()
        client.chat.completions.create.return_value = _response("stop")
        with patch("magent.core.llm_chat._llama_extras", return_value=True):
            complete_chat(
                client,
                model="m",
                messages=[{"role": "user", "content": "hi"}],
                tools=None,
                stream=False,
                thinking=False,
            )
        kwargs = client.chat.completions.create.call_args.kwargs
        self.assertEqual(
            kwargs["extra_body"]["chat_template_kwargs"], {"enable_thinking": False}
        )

    def test_thinking_default_sends_no_template_kwargs(self) -> None:
        client = MagicMock()
        client.chat.completions.create.return_value = _response("stop")
        with patch("magent.core.llm_chat._llama_extras", return_value=True):
            complete_chat(
                client,
                model="m",
                messages=[{"role": "user", "content": "hi"}],
                tools=None,
                stream=False,
            )
        kwargs = client.chat.completions.create.call_args.kwargs
        self.assertNotIn("chat_template_kwargs", kwargs.get("extra_body") or {})


if __name__ == "__main__":
    unittest.main()
