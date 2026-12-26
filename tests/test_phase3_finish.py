# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Phase 3 finish: Bedrock/Vertex, provider context sizes, usage/cost + budget, roles, provider switch."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from magent import providers
from magent.core import user_config
from magent.core.llm_stream_stats import StreamProgress, apply_usage


class _Env(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        root = Path(self._td.name)
        self.cfg = root / "config.toml"
        self._patches = [
            patch.dict(os.environ, {"MAGENT_CONFIG_FILE": str(self.cfg)}),
            patch("magent.config.AGENT_STATE_DIR", root / "state"),
        ]
        for p in self._patches:
            p.start()
        for k in ("MAGENT_PROVIDER", "MAGENT_ALLOW_CLOUD", "MAGENT_SESSION_BUDGET_USD", "OPENROUTER_API_KEY"):
            os.environ.pop(k, None)
        from magent.providers import model_info, roles

        model_info.clear_cache()
        roles.clear_clients()

    def tearDown(self) -> None:
        for p in reversed(self._patches):
            p.stop()
        self._td.cleanup()

    def write(self, data: dict) -> None:
        user_config.save_data(self.cfg, data)


class CloudPlatformTests(_Env):
    def test_bedrock_and_vertex_entries(self) -> None:
        self.write(
            {
                "providers": {
                    "aws": {"kind": "anthropic", "preset": "bedrock", "region": "eu-central-1"},
                    "gcp": {"kind": "anthropic", "platform": "vertex", "project_id": "p1", "region": "global"},
                    "bad": {"kind": "anthropic", "platform": "azure-ish"},
                }
            }
        )
        found = providers.configured_providers()
        self.assertNotIn("bad", found)  # unknown platform is refused, not guessed
        aws, gcp = found["aws"], found["gcp"]
        self.assertEqual((aws.platform, aws.options["region"]), ("bedrock", "eu-central-1"))
        self.assertEqual(gcp.options, {"project_id": "p1", "region": "global"})
        self.assertFalse(aws.is_local)
        self.assertIn("Amazon Bedrock (eu-central-1)", aws.where)
        from magent.providers.registry import _consent_key

        self.assertNotEqual(_consent_key(aws), _consent_key(gcp))

    def test_bedrock_client_has_no_fallbacks_and_no_model_list(self) -> None:
        import anthropic

        from magent.providers.anthropic_adapter import AnthropicChatClient, ClaudeUnavailable, default_model

        made = {}

        class FakeMantle:
            def __init__(self, **kw):
                made.update(kw)
                self.base_url = "https://bedrock-mantle.eu-central-1.api.aws/anthropic"

        with patch.object(anthropic, "AnthropicBedrockMantle", FakeMantle):
            c = AnthropicChatClient(platform="bedrock", options={"region": "eu-central-1", "aws_profile": "dev"})
        self.assertEqual((made["aws_region"], made["aws_profile"]), ("eu-central-1", "dev"))
        self.assertFalse(c._use_fallbacks())
        with self.assertRaises(ClaudeUnavailable):
            c.models.list()
        self.assertEqual(default_model("bedrock"), "anthropic.claude-opus-5-5")
        self.assertEqual(default_model(""), "claude-opus-5-6")

    def test_vertex_client_defaults_to_global(self) -> None:
        import anthropic

        from magent.providers.anthropic_adapter import AnthropicChatClient

        made = {}

        class FakeVertex:
            def __init__(self, **kw):
                made.update(kw)

        with patch.object(anthropic, "AnthropicVertex", FakeVertex):
            AnthropicChatClient(platform="vertex", options={"project_id": "p1"})
        self.assertEqual((made["project_id"], made["region"]), ("p1", "global"))

    def test_data_sharing_hint(self) -> None:
        from magent.core.llm_errors import friendly_llm_error

        msg = friendly_llm_error("Error 403: model requires data sharing")
        self.assertIn("claude-opus-5-5", msg)


class ContextSizeTests(_Env):
    def test_claude_api_context_from_models_api(self) -> None:
        self.write({"default": {"provider": "claude"}, "providers": {"claude": {"kind": "anthropic"}}})
        calls = []

        class Models:
            def retrieve(self, model_id):
                calls.append(model_id)
                return SimpleNamespace(max_input_tokens=1_000_000)

        fake = SimpleNamespace(models=Models())
        with patch("magent.providers.registry.create_client", return_value=fake):
            from magent.core.llm_limits import loaded_context_tokens

            self.assertEqual(loaded_context_tokens("claude-opus-5-6"), 1_000_000)
            self.assertEqual(loaded_context_tokens("claude-opus-5-6"), 1_000_000)
        self.assertEqual(calls, ["claude-opus-5-6"])  # cached

    def test_openai_compatible_list_fields(self) -> None:
        from magent.providers.model_info import context_tokens

        p = providers.Provider(name="r", kind="openai-compatible", base_url="https://openrouter.ai/api/v1")
        rows = [SimpleNamespace(id="x/a", model_extra={"context_length": 131072})]
        fake = SimpleNamespace(models=SimpleNamespace(list=lambda: rows))
        with patch("magent.providers.registry.create_client", return_value=fake):
            self.assertEqual(context_tokens(p, "x/a"), 131072)
            self.assertIsNone(context_tokens(p, "x/missing"))

    def test_local_and_ollama_keep_local_lookup(self) -> None:
        from magent.providers.model_info import context_tokens

        self.assertIsNone(context_tokens(providers.Provider(name="o", kind="ollama"), "m"))
        with patch("magent.core.lmstudio.model_context_tokens", return_value=32768) as local:
            from magent.core.llm_limits import loaded_context_tokens

            self.assertEqual(loaded_context_tokens("qwen"), 32768)  # implicit provider: local server
            local.assert_called_once()


class UsageTests(_Env):
    def test_cache_fields_from_both_providers(self) -> None:
        p = StreamProgress()
        apply_usage(p, SimpleNamespace(prompt_tokens=100, completion_tokens=5, total_tokens=105,
                                       cache_read_input_tokens=60, cache_creation_input_tokens=30))
        self.assertEqual((p.cache_read_tokens, p.cache_write_tokens), (60, 30))
        q = StreamProgress()
        apply_usage(q, {"prompt_tokens": 50, "completion_tokens": 1, "prompt_tokens_details": {"cached_tokens": 40}})
        self.assertEqual(q.cache_read_tokens, 40)

    def test_cost_local_free_cloud_priced_and_overrides(self) -> None:
        from magent.core.usage import UsageTracker, cost_usd, Totals

        t = UsageTracker()
        local = providers.Provider(name="local", kind="llama-server", implicit=True)
        claude = providers.Provider(name="claude", kind="anthropic")
        prog = SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=100_000, cache_read_tokens=0,
                               cache_write_tokens=0)
        t.record(local, "qwen", prog)
        t.record(claude, "claude-opus-5-6", prog)
        cost, unknown = t.total_cost()
        self.assertAlmostEqual(cost, 4.0 + 2.0)  # $4/M in + $20/M out x 0.1M; local adds nothing
        self.assertFalse(unknown)
        self.assertTrue(any("local, $0" in line for line in t.lines()))
        # Cache reads are billed at the cache price, not the input price.
        cached = Totals(calls=1, input=1_000_000, output=0, cache_read=1_000_000)
        self.assertAlmostEqual(cost_usd("claude-opus-5-6", cached), 0.20)
        # Bedrock ids map to the same row; config.toml [prices] wins over the built-in table.
        self.write({"prices": {"claude-opus-5-6": {"input": 1.0, "output": 1.0}}})
        self.assertAlmostEqual(cost_usd("anthropic.claude-opus-5-6", Totals(input=1_000_000)), 1.0)
        self.assertIsNone(cost_usd("some/unknown-model", Totals(input=10)))

    def test_budget_asks_then_allows_another_step(self) -> None:
        from magent.core.usage import UsageTracker

        os.environ["MAGENT_SESSION_BUDGET_USD"] = "1"
        try:
            t = UsageTracker()
            claude = providers.Provider(name="claude", kind="anthropic")
            self.assertIsNone(t.over_budget())
            t.record(claude, "claude-opus-5-6", SimpleNamespace(prompt_tokens=300_000, completion_tokens=0))
            self.assertEqual(t.over_budget()[1], 1.0)  # $1.20 spent
            t.allow_more()
            self.assertIsNone(t.over_budget())
            t.record(claude, "claude-opus-5-6", SimpleNamespace(prompt_tokens=200_000, completion_tokens=0))
            self.assertIsNone(t.over_budget())  # $2.00 < $1.20 + $1
            t.record(claude, "claude-opus-5-6", SimpleNamespace(prompt_tokens=300_000, completion_tokens=0))
            self.assertIsNotNone(t.over_budget())
        finally:
            os.environ.pop("MAGENT_SESSION_BUDGET_USD", None)

    def test_complete_chat_records_usage(self) -> None:
        from magent.core import llm_chat
        from magent.core.usage import SESSION

        SESSION.reset()
        msg = SimpleNamespace(content="hi", tool_calls=None)
        resp = SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")],
                               usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2, total_tokens=12))
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **k: resp)))
        with patch.object(llm_chat, "_llama_extras", return_value=False):
            _m, err, _p = llm_chat.complete_chat(client, model="m1", messages=[{"role": "user", "content": "x"}],
                                                 tools=None, stream=False)
        self.assertIsNone(err)
        rows = SESSION.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0][2], rows[0][3].input, rows[0][3].output), ("m1", 10, 2))
        SESSION.reset()


class RoleTests(_Env):
    def test_unset_role_uses_main(self) -> None:
        from magent.providers.roles import role_client

        main = object()
        self.assertEqual(role_client("compact", main, "m"), (main, "m"))

    def test_role_uses_configured_provider(self) -> None:
        self.write(
            {
                "providers": {"vllm": {"kind": "openai-compatible", "base_url": "http://127.0.0.1:8000/v1",
                                       "model": "small"}},
                "roles": {"compact": {"provider": "vllm"}},
            }
        )
        from magent.providers.roles import role_client

        client, model = role_client("compact", object(), "big")
        self.assertEqual(model, "small")
        self.assertIn("127.0.0.1:8000", str(client.base_url))

    def test_blocked_cloud_role_falls_back_to_main(self) -> None:
        self.write(
            {
                "providers": {"claude": {"kind": "anthropic"}},
                "roles": {"vision": {"provider": "claude", "model": "claude-haiku-5-5"}},
                "privacy": {"allow_cloud_providers": False},
            }
        )
        from magent.providers.roles import role_client

        main = object()
        self.assertEqual(role_client("vision", main, "m"), (main, "m"))  # nothing leaves the machine
        from magent.core.vision_bridge import vision_bridge_configured

        with patch("magent.config.VISION_MODEL_ID", ""), patch("magent.config.VISION_LLAMA_ENABLED", False):
            self.assertFalse(vision_bridge_configured())

    def test_claude_models_read_images(self) -> None:
        from magent.core.vision import model_supports_vision

        self.assertTrue(model_supports_vision("claude-opus-5-6"))
        self.assertTrue(model_supports_vision("anthropic.claude-opus-5-5"))


class SwitchTests(_Env):
    def _session(self):
        return SimpleNamespace(client=None, model_id="old", refresh_system_prompt=lambda: None)

    def test_switch_to_local_vllm_saves_default(self) -> None:
        self.write({"providers": {"vllm": {"kind": "openai-compatible", "base_url": "http://127.0.0.1:8000/v1"}}})
        from magent.core.provider_switch import provider_rows, switch_provider

        s = self._session()
        with patch("magent.core.startup._provider_model", return_value=(True, "served")):
            res = switch_provider(s, "vllm", confirm=lambda _t: self.fail("local needs no consent"))
        self.assertTrue(res.ok, res.message)
        self.assertEqual(s.model_id, "served")
        self.assertIsNotNone(s.client)
        self.assertEqual(user_config.load(self.cfg)["default"]["provider"], "vllm")
        self.assertTrue(next(r for r in provider_rows() if r["name"] == "vllm")["active"])

    def test_cloud_switch_needs_consent(self) -> None:
        self.write({"providers": {"claude": {"kind": "anthropic"}}})
        from magent.core.provider_switch import switch_provider

        s = self._session()
        shown = []
        res = switch_provider(s, "claude", confirm=lambda t: shown.append(t) or False)
        self.assertFalse(res.ok)
        self.assertIn("sends to", shown[0])
        self.assertEqual(s.model_id, "old")
        self.assertFalse(providers.has_consent(providers.configured_providers()["claude"]))

    def test_cloud_lock_wins(self) -> None:
        self.write({"providers": {"claude": {"kind": "anthropic"}}, "privacy": {"allow_cloud_providers": False}})
        from magent.core.provider_switch import switch_provider

        res = switch_provider(self._session(), "claude", confirm=lambda _t: True)
        self.assertFalse(res.ok)
        self.assertIn("turned off", res.message)

    def test_env_choice_follows_switch(self) -> None:
        self.write({"providers": {"a": {"kind": "openai-compatible", "base_url": "http://127.0.0.1:1/v1"},
                                  "b": {"kind": "openai-compatible", "base_url": "http://127.0.0.1:2/v1"}}})
        os.environ["MAGENT_PROVIDER"] = "a"
        try:
            from magent.core.provider_switch import switch_provider

            with patch("magent.core.startup._provider_model", return_value=(True, "m")):
                self.assertTrue(switch_provider(self._session(), "b", confirm=lambda _t: True).ok)
            self.assertEqual(providers.active_provider().name, "b")
        finally:
            os.environ.pop("MAGENT_PROVIDER", None)


class SlashTests(_Env):
    def test_usage_and_provider_list_commands(self) -> None:
        from magent.interface.commands import handle_slash_command, slash_command_is_passive

        lines: list[str] = []
        ui = SimpleNamespace(status=lines.append, error=lines.append, confirm_action=lambda _r: False)
        session = SimpleNamespace(turn_running=False)
        self.assertTrue(handle_slash_command("/usage", session=session, ui=ui).handled)
        self.assertTrue(any("Usage" in line for line in lines))
        lines.clear()
        self.write({"providers": {"vllm": {"kind": "openai-compatible", "base_url": "http://127.0.0.1:8000/v1"}}})
        self.assertTrue(handle_slash_command("/provider", session=session, ui=ui).handled)
        self.assertTrue(any("vllm" in line and "local" in line for line in lines))
        self.assertTrue(slash_command_is_passive("/provider"))
        self.assertFalse(slash_command_is_passive("/provider use vllm"))
        lines.clear()
        busy = SimpleNamespace(turn_running=True)
        handle_slash_command("/provider use vllm", session=busy, ui=ui)
        self.assertIn("Wait for the current turn", lines[0])


if __name__ == "__main__":
    unittest.main()
