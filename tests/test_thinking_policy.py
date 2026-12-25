# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from magent.core.llm_chat import complete_chat
from magent.core.thinking_policy import needs_thinking, step_thinking
from magent.core.turn_guidance import push_guidance

QWEN4 = "qwen4-35b-a3b-ud-iq4_xs-00001-of-00002"
QWEN3_CODER = "qwen3-coder-30b-a3b-instruct-q4_k_s"


def _tool(result: dict) -> dict:
    return {"role": "tool", "tool_call_id": "c1", "content": json.dumps(result)}


def _history(*tail: dict) -> list[dict]:
    return [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "fix the header"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1"}]},
        *tail,
    ]


class NeedsThinkingTests(unittest.TestCase):
    def test_success_tool_result_skips_thinking(self) -> None:
        self.assertFalse(needs_thinking(_history(_tool({"success": True, "content": "x"}))))

    def test_failed_tool_result_thinks(self) -> None:
        msgs = _history(
            _tool({"success": True}),
            _tool({"success": False, "error": "old_string not found"}),
        )
        self.assertTrue(needs_thinking(msgs))

    def test_gate_nudge_thinks(self) -> None:
        msgs = _history(_tool({"success": True}))
        push_guidance(msgs, "Delivery gate: page still broken")
        self.assertTrue(needs_thinking(msgs))

    def test_new_user_message_thinks(self) -> None:
        self.assertTrue(needs_thinking(_history({"role": "user", "content": "now the footer"})))

    def test_non_json_tool_result_skips_thinking(self) -> None:
        msgs = _history({"role": "tool", "tool_call_id": "c1", "content": "plain text"})
        self.assertFalse(needs_thinking(msgs))

    def _after_call(self, name: str) -> list[dict]:
        return [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "fix the fonts"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": name, "arguments": "{}"}}
                ],
            },
            _tool({"success": True}),
        ]

    def test_after_report_issues_thinks(self) -> None:
        self.assertTrue(needs_thinking(self._after_call("report_issues")))

    def test_after_update_plan_thinks(self) -> None:
        self.assertTrue(needs_thinking(self._after_call("update_plan")))

    def test_after_read_file_skips_thinking(self) -> None:
        self.assertFalse(needs_thinking(self._after_call("read_file")))

    def test_planning_tool_as_object_thinks(self) -> None:
        msgs = self._after_call("report_issues")
        fn = SimpleNamespace(name="report_issues", arguments="{}")
        msgs[2]["tool_calls"] = [SimpleNamespace(id="c1", function=fn)]
        self.assertTrue(needs_thinking(msgs))

    def test_only_results_since_last_reply_count(self) -> None:
        msgs = _history(
            _tool({"success": False, "error": "boom"}),
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c2"}]},
            _tool({"success": True}),
        )
        self.assertFalse(needs_thinking(msgs))


class StepThinkingTests(unittest.TestCase):
    def test_first_step_thinks(self) -> None:
        msgs = _history(_tool({"success": True}))
        self.assertTrue(step_thinking(QWEN4, msgs, iteration=1))

    def test_routine_step_skips_thinking(self) -> None:
        msgs = _history(_tool({"success": True}))
        self.assertFalse(step_thinking(QWEN4, msgs, iteration=3))

    def test_non_adaptive_model_leaves_default(self) -> None:
        msgs = _history(_tool({"success": False}))
        self.assertIsNone(step_thinking(QWEN3_CODER, msgs, iteration=1))
        self.assertIsNone(step_thinking(QWEN3_CODER, msgs, iteration=3))

    def test_disabled_by_setting(self) -> None:
        with patch("magent.config.ADAPTIVE_THINKING_ENABLED", False):
            self.assertIsNone(step_thinking(QWEN4, _history(), iteration=1))

    def test_disabled_with_model_profiles(self) -> None:
        with patch("magent.config.MODEL_PROFILES_ENABLED", False):
            self.assertIsNone(step_thinking(QWEN4, _history(), iteration=1))


def _response() -> SimpleNamespace:
    msg = SimpleNamespace(content="", tool_calls=None)
    choice = SimpleNamespace(message=msg, finish_reason="stop")
    return SimpleNamespace(choices=[choice], usage=None)


def _sent_kwargs(model: str, **call) -> dict:
    client = MagicMock()
    client.chat.completions.create.return_value = _response()
    with patch("magent.core.llm_chat._llama_extras", return_value=True), patch(
        "magent.core.llm_chat.LLM_TOP_P", None
    ), patch("magent.core.llm_chat.LLM_TOP_K", None), patch(
        "magent.core.llm_chat.LLM_REPEAT_PENALTY", None
    ):
        complete_chat(
            client,
            model=model,
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            stream=False,
            **call,
        )
    return client.chat.completions.create.call_args.kwargs


class AdaptiveSamplingTests(unittest.TestCase):
    def test_thinking_step_uses_thinking_sampling(self) -> None:
        kwargs = _sent_kwargs(QWEN4, thinking=True, temperature=0.12)
        self.assertEqual(kwargs["temperature"], 0.6)
        self.assertEqual(kwargs["top_p"], 0.95)
        self.assertEqual(kwargs["extra_body"]["top_k"], 20)
        self.assertEqual(
            kwargs["extra_body"]["chat_template_kwargs"], {"enable_thinking": True}
        )

    def test_non_thinking_step_keeps_edit_temperature(self) -> None:
        kwargs = _sent_kwargs(QWEN4, thinking=False, temperature=0.12)
        self.assertEqual(kwargs["temperature"], 0.12)
        self.assertEqual(kwargs["top_p"], 0.8)
        self.assertEqual(
            kwargs["extra_body"]["chat_template_kwargs"], {"enable_thinking": False}
        )

    def test_non_adaptive_model_unchanged(self) -> None:
        kwargs = _sent_kwargs(QWEN3_CODER, temperature=0.12)
        self.assertEqual(kwargs["temperature"], 0.12)
        self.assertNotIn("top_p", kwargs)
        self.assertNotIn("extra_body", kwargs)

    def test_top_k_and_repeat_penalty_go_through_extra_body(self) -> None:
        client = MagicMock()
        client.chat.completions.create.return_value = _response()
        with patch("magent.core.llm_chat._llama_extras", return_value=True), patch(
            "magent.core.llm_chat.LLM_TOP_K", 40
        ), patch("magent.core.llm_chat.LLM_REPEAT_PENALTY", 1.1):
            complete_chat(
                client,
                model="m",
                messages=[{"role": "user", "content": "hi"}],
                tools=None,
                stream=False,
            )
        kwargs = client.chat.completions.create.call_args.kwargs
        self.assertNotIn("top_k", kwargs)
        self.assertNotIn("repeat_penalty", kwargs)
        self.assertEqual(kwargs["extra_body"]["top_k"], 40)
        self.assertEqual(kwargs["extra_body"]["repeat_penalty"], 1.1)


if __name__ == "__main__":
    unittest.main()
