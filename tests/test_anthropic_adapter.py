# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Claude adapter: OpenAI dicts ↔ Messages API, request rules, streamed events → OpenAI chunks (no network)."""

from __future__ import annotations

import os
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from magent.providers import anthropic_adapter as aa
from magent.providers.base import Provider

CLAUDE = Provider(name="claude", kind="anthropic", api_key_env="ANTHROPIC_API_KEY")


def _tc(i: str, name: str, args: str) -> dict:
    return {"id": i, "type": "function", "function": {"name": name, "arguments": args}}


class TranslateTests(unittest.TestCase):
    def test_parallel_tool_results_in_one_user_message(self) -> None:
        system, msgs = aa.translate_messages(
            [
                {"role": "system", "content": "You are mAgent."},
                {"role": "user", "content": "read both"},
                {"role": "assistant", "content": "", "tool_calls": [_tc("t1", "read_file", '{"path":"a"}'),
                                                                    _tc("t2", "read_file", '{"path":"b"}')]},
                {"role": "tool", "tool_call_id": "t1", "content": "A"},
                {"role": "tool", "tool_call_id": "t2", "content": "B"},
                {"role": "user", "content": "now edit"},
            ]
        )
        self.assertEqual(system, "You are mAgent.")
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant", "user"])
        self.assertEqual([b["type"] for b in msgs[1]["content"]], ["tool_use", "tool_use"])
        self.assertEqual(msgs[1]["content"][0]["input"], {"path": "a"})
        kinds = [b["type"] for b in msgs[2]["content"]]
        self.assertEqual(kinds, ["tool_result", "tool_result", "text"])  # results first, one message

    def test_images_system_notes_and_no_prefill(self) -> None:
        _s, msgs = aa.translate_messages(
            [
                {"role": "user", "content": [{"type": "text", "text": "see"},
                                             {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
                {"role": "system", "content": "Budget low."},
                {"role": "assistant", "content": "ok", "reasoning_content": "x", "native": {"x": 1}},
            ]
        )
        img = msgs[0]["content"][1]
        self.assertEqual(img["source"], {"type": "base64", "media_type": "image/png", "data": "AAAA"})
        self.assertIn("[System note]", msgs[0]["content"][2]["text"])
        self.assertEqual(msgs[1], {"role": "assistant", "content": [{"type": "text", "text": "ok"}]})
        self.assertEqual(msgs[-1]["role"], "user")  # trailing assistant would be a prefill (400)

    def test_orphans_repaired(self) -> None:
        _s, msgs = aa.translate_messages(
            [
                {"role": "user", "content": "go"},
                {"role": "assistant", "content": None, "tool_calls": [_tc("t1", "x", "not json")]},
                {"role": "tool", "tool_call_id": "zzz", "content": "stray"},
            ]
        )
        self.assertEqual(msgs[1]["content"][0]["input"], {})
        results = [b for b in msgs[2]["content"] if b.get("type") == "tool_result"]
        self.assertEqual([r["tool_use_id"] for r in results], ["t1"])
        self.assertTrue(results[0]["is_error"])


class RequestTests(unittest.TestCase):
    def test_request_rules(self) -> None:
        tools = [{"type": "function", "function": {"name": "read_file", "description": "d",
                                                  "parameters": {"type": "object", "properties": {}}}}]
        base = {"model": "claude-opus-5-6", "messages": [{"role": "user", "content": "hi"}], "temperature": 0.2,
                "top_p": 0.9, "tools": tools, "tool_choice": "required", "max_tokens": 4096}
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MAGENT_CLAUDE_EFFORT", None)
            req = aa.build_request({**base, "stream": True, "extra_body": {"magent_thinking": False}},
                                   use_fallbacks=True)
        for banned in ("temperature", "top_p", "top_k", "extra_body", "stream_options"):
            self.assertNotIn(banned, req)
        self.assertEqual(req["tool_choice"], {"type": "auto"})
        self.assertTrue(req["tools"][0]["eager_input_streaming"])
        self.assertEqual(req["thinking"], {"type": "adaptive", "display": "summarized"})
        self.assertEqual(req["output_config"], {"effort": "medium"})
        self.assertEqual(req["max_tokens"], aa.STREAM_MAX_TOKENS)
        self.assertEqual(req["cache_control"], {"type": "ephemeral"})
        self.assertEqual((req["betas"], req["fallbacks"]), ([aa.FALLBACK_BETA], "default"))
        plain = aa.build_request({**base, "stream": False}, use_fallbacks=False)
        self.assertNotIn("eager_input_streaming", plain["tools"][0])
        self.assertNotIn("betas", plain)
        self.assertEqual(plain["output_config"]["effort"], "high")
        with patch.dict(os.environ, {"MAGENT_CLAUDE_EFFORT": "xhigh"}):
            self.assertEqual(aa.build_request(base, use_fallbacks=False)["output_config"]["effort"], "xhigh")


def _events(stop: str = "tool_use", details=None) -> list:
    return [
        NS(type="message_start", message=NS(usage=NS(input_tokens=100, cache_read_input_tokens=900,
                                                      cache_creation_input_tokens=0))),
        NS(type="content_block_start", index=0, content_block=NS(type="thinking")),
        NS(type="content_block_delta", index=0, delta=NS(type="thinking_delta", thinking="planning")),
        NS(type="content_block_start", index=1, content_block=NS(type="text")),
        NS(type="content_block_delta", index=1, delta=NS(type="text_delta", text="Reading it.")),
        NS(type="content_block_start", index=2, content_block=NS(type="tool_use", id="toolu_1", name="read_file")),
        NS(type="content_block_delta", index=2, delta=NS(type="input_json_delta", partial_json='{"path":')),
        NS(type="content_block_delta", index=2, delta=NS(type="input_json_delta", partial_json='"README.md"}')),
        NS(type="content_block_stop", index=2),
        NS(type="message_delta", delta=NS(stop_reason=stop, stop_details=details), usage=NS(output_tokens=42)),
        NS(type="message_stop"),
    ]


class _FakeClaudeClient:
    def __init__(self, events: list, fail: Exception | None = None) -> None:
        self.calls: list[dict] = []
        self._events, self._fail = events, fail
        self._magent_provider = CLAUDE
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._fail:
            raise self._fail
        return aa._Stream(iter(self._events))


class StreamThroughLoopTests(unittest.TestCase):
    def _run(self, client):
        from magent.core.llm_chat import complete_chat

        return complete_chat(client, model="claude-opus-5-6", messages=[{"role": "user", "content": "x"}],
                             tools=None, stream=True, thinking=False)

    def test_tool_call_assembled(self) -> None:
        client = _FakeClaudeClient(_events())
        msg, err, progress = self._run(client)
        self.assertIsNone(err)
        self.assertEqual(msg.content, "Reading it.")
        self.assertEqual(len(msg.tool_calls), 1)
        self.assertEqual(msg.tool_calls[0].id, "toolu_1")
        self.assertEqual(msg.tool_calls[0].function.name, "read_file")
        self.assertEqual(msg.tool_calls[0].function.arguments, '{"path":"README.md"}')
        self.assertEqual(progress.finish_reason, "tool_calls")
        self.assertEqual(progress.prompt_tokens, 1000)  # cached input counts as prompt
        self.assertEqual(progress.completion_tokens, 42)
        self.assertGreater(progress.reasoning_chars, 0)
        sent = client.calls[0]
        self.assertEqual(sent["extra_body"], {"magent_thinking": False})
        self.assertFalse({"top_k", "cache_prompt", "chat_template_kwargs"} & set(sent.get("extra_body") or {}))

    def test_no_tools_after_refusal_or_cutoff(self) -> None:
        for stop in ("refusal", "max_tokens", "schema_enforcement_failed"):
            details = NS(category="cyber", explanation="policy") if stop == "refusal" else None
            msg, err, _p = self._run(_FakeClaudeClient(_events(stop, details)))
            self.assertIsNone(err)
            self.assertFalse(msg.tool_calls, stop)
        msg, _e, _p = self._run(_FakeClaudeClient(_events("refusal", NS(category="cyber", explanation="p"))))
        self.assertIn("declined", msg.content)

    def test_sdk_retries_alone(self) -> None:
        client = _FakeClaudeClient([], fail=RuntimeError("connection error: overloaded"))
        msg, err, _p = self._run(client)
        self.assertIsNone(msg)
        self.assertIn("overloaded", err)
        self.assertEqual(len(client.calls), 1)  # no second retry layer


class NonStreamTests(unittest.TestCase):
    def test_response_shape(self) -> None:
        msg = NS(content=[NS(type="thinking", thinking=""), NS(type="text", text="Done."),
                          NS(type="tool_use", id="t9", name="list_directory", input={"path": "."})],
                 stop_reason="tool_use", stop_details=None, model="claude-opus-5-6",
                 usage=NS(input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0))
        r = aa.to_openai_response(msg)
        self.assertEqual(r.choices[0].finish_reason, "tool_calls")
        self.assertEqual(r.choices[0].message.tool_calls[0].function.arguments, '{"path": "."}')
        self.assertEqual(r.usage.total_tokens, 15)


class RegistryTests(unittest.TestCase):
    def test_create_client_without_network(self) -> None:
        from magent.providers import create_client, provider_of

        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-ant-test"}):
            client = create_client(CLAUDE)
        self.assertIsInstance(client, aa.AnthropicChatClient)
        self.assertIs(provider_of(client), CLAUDE)
        self.assertFalse(CLAUDE.is_local)
        with patch.dict(os.environ, {"MAGENT_CLAUDE_FALLBACKS": "0"}):
            self.assertFalse(client._use_fallbacks())
        proxied = aa.AnthropicChatClient(api_key="k", base_url="http://127.0.0.1:9/")
        self.assertFalse(proxied._use_fallbacks())


if __name__ == "__main__":
    unittest.main()
