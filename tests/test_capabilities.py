# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Phase 4.1/4.2: model capabilities, tiers and tier-derived knobs."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from magent import config
from magent.core import capabilities as cap
from magent.core.llm_limits import UNKNOWN_CONTEXT_CHARS, effective_context_char_limit
from magent.platform.hardware import Gpu, Hardware


def _hw(vram_gib: int = 0, *, apple_ram_gib: int = 0) -> Hardware:
    gpus: tuple[Gpu, ...] = ()
    if vram_gib:
        gpus = (Gpu(name="GPU", vram_mib=vram_gib * 1024, vendor="nvidia"),)
    if apple_ram_gib:
        gpus = (Gpu(name="Apple GPU", vram_mib=apple_ram_gib * 1024 * 2 // 3, vendor="apple"),)
    return Hardware(os="windows", arch="x64", cpu_cores=16, ram_mib=32 * 1024, gpus=gpus)


def _local(model_id: str, *, hw: Hardware | None = None, ctx: int | None = 49152, env=None, meta=None):
    return cap.resolve(
        model_id,
        provider_kind="llama-server",
        local=True,
        same_machine=True,
        context_window=ctx,
        gguf_meta=meta,
        hardware=hw,
        env=env or {},
    )


def _cloud(model_id: str, kind: str = "openai-compatible", env=None, ctx: int | None = None):
    return cap.resolve(
        model_id, provider_kind=kind, local=False, same_machine=False, context_window=ctx, env=env or {}
    )


class ParseTests(unittest.TestCase):
    def test_param_counts(self) -> None:
        cases = {
            "Qwen3-Coder-30B-A3B-Instruct-Q4_K_S.gguf": (30.0, 3.0),
            "qwen2.5-coder-7b-instruct": (7.0, None),
            "mixtral-8x7b": (56.0, None),
            "gemma-3n-e4b": (None, None),
            "llama-3.3-70b": (70.0, None),
            "qwen2.5-coder-1.5b": (1.5, None),
            "claude-opus-5-6": (None, None),
            "": (None, None),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(cap.parse_param_count(text), expected)

    def test_gguf_facts(self) -> None:
        meta = {
            "general.architecture": "qwen3moe",
            "general.size_label": "30B-A3B",
            "qwen3moe.context_length": 262144,
            "qwen3moe.expert_count": 128,
        }
        self.assertEqual(
            cap.gguf_facts(meta),
            {"params_b": 30.0, "active_params_b": 3.0, "trained_context": 262144, "experts": 128},
        )
        self.assertEqual(cap.gguf_facts({"general.parameter_count": 8_030_000_000}), {"params_b": 8.0})
        self.assertEqual(cap.gguf_facts(None), {})

    def test_llama_ctx_arg(self) -> None:
        self.assertEqual(cap.llama_ctx_arg("--jinja -c 49152 -ngl 99"), 49152)
        self.assertEqual(cap.llama_ctx_arg("--ctx-size=65536 --n-cpu-moe 48"), 65536)
        self.assertEqual(cap.llama_ctx_arg("--ctx-size 32768"), 32768)
        self.assertIsNone(cap.llama_ctx_arg("-c 0"))
        self.assertIsNone(cap.llama_ctx_arg("--cache-type-k q8_0 -cb"))
        self.assertIsNone(cap.llama_ctx_arg(""))


class TierTests(unittest.TestCase):
    def test_small_gpu_keeps_30b_moe_compact(self) -> None:
        # The Phase 0 baseline setup (30B-A3B on a 4 GB GPU) must stay on today's behaviour.
        c = _local("qwen3-coder-30b-a3b", hw=_hw(4))
        self.assertEqual(c.tier, "compact")
        self.assertIn("4 GB", c.tier_reason)

    def test_big_gpu_unlocks_standard_and_large(self) -> None:
        self.assertEqual(_local("qwen3-coder-30b-a3b", hw=_hw(24)).tier, "standard")
        self.assertEqual(_local("llama-3.3-70b", hw=_hw(48)).tier, "large")
        self.assertEqual(_local("llama-3.3-70b", hw=_hw(apple_ram_gib=128)).tier, "large")

    def test_small_models_compact(self) -> None:
        self.assertEqual(_local("qwen2.5-coder-7b", hw=_hw(24)).tier, "compact")
        self.assertEqual(_local("my-finetune", hw=_hw(24)).tier, "compact")  # unknown size, local

    def test_short_context_is_compact(self) -> None:
        c = _local("qwen3-coder-30b-a3b", hw=_hw(24), ctx=16384)
        self.assertEqual(c.tier, "compact")
        self.assertIn("context", c.tier_reason)

    def test_gguf_size_beats_model_id(self) -> None:
        meta = {"general.architecture": "llama", "general.size_label": "70B", "llama.context_length": 131072}
        c = _local("local-model", hw=_hw(48), meta=meta, ctx=None)
        self.assertEqual((c.tier, c.params_b, c.context_window), ("large", 70.0, 131072))
        self.assertEqual(c.sources, {"params": "gguf", "context": "gguf (trained)"})

    def test_lan_server_not_capped_by_this_machine(self) -> None:
        c = cap.resolve(
            "llama-3.3-70b", provider_kind="openai-compatible", local=True, same_machine=False,
            context_window=65536, hardware=_hw(4), env={},
        )
        self.assertEqual(c.tier, "large")

    def test_cloud(self) -> None:
        claude = _cloud("claude-opus-5-6", kind="anthropic")
        self.assertEqual(
            (claude.tier, claude.tool_calling, claude.vision, claude.thinking),
            ("frontier", "native", True, "anthropic"),
        )
        self.assertEqual(_cloud("gpt-5").tier, "frontier")
        self.assertEqual(_cloud("openai/o3").tier, "frontier")
        self.assertEqual(_cloud("deepseek-chat").tier, "large")
        self.assertEqual(_cloud("some-hosted-model").tier, "standard")
        self.assertEqual(_cloud("qwen2.5-coder-7b").tier, "compact")
        # Frontier models keep their tier even when a provider reports a small window.
        self.assertEqual(_cloud("claude-sonnet-5-6", kind="anthropic", ctx=16000).tier, "frontier")

    def test_local_tools_are_not_native(self) -> None:
        self.assertEqual(_local("qwen3-coder-30b-a3b", hw=_hw(24)).tool_calling, "local")

    def test_user_pins_win(self) -> None:
        self.assertEqual(_local("qwen2.5-coder-7b", env={"MAGENT_MODEL_TIER": "large"}).tier, "large")
        self.assertEqual(_cloud("claude-opus-5-6", kind="anthropic", env={"MAGENT_LOW_MEMORY": "1"}).tier, "compact")
        # Power profile describes the machine (RAM), not the model: a small GPU stays compact.
        power = _local("qwen3-coder-30b-a3b", hw=_hw(4), env={"MAGENT_POWER_PROFILE": "1"})
        self.assertEqual(power.tier, "compact")
        self.assertEqual(_local("llama-3.3-70b", hw=_hw(48), env={"MAGENT_POWER_PROFILE": "1"}).tier, "large")
        # Unknown pin values are ignored.
        self.assertEqual(_local("qwen2.5-coder-7b", env={"MAGENT_MODEL_TIER": "huge"}).tier, "compact")


class KnobTests(unittest.TestCase):
    def setUp(self) -> None:
        cap.clear_cache()

    def tearDown(self) -> None:
        cap.clear_cache()

    def test_compact_is_pre_phase4_default(self) -> None:
        self.assertEqual(
            cap.TIER_KNOBS["compact"],
            {
                "TOOL_SCHEMA_COMPACT": True,
                "COMPACT_SYSTEM_PROMPT": True,
                "MAX_AGENT_ITERATIONS": 40,
                "MAX_HARNESS_EDIT_ITERATIONS": 26,
                "MAX_READ_TURN_ITERATIONS": 20,
                "MAX_EDIT_LINES_PER_FILE_PER_TURN": 300,
                "CONTEXT_LIMIT_CHARS": 120_000,
                "EDIT_STRATEGY_PIVOT_AT": 15,
                "TOOL_READ_FILE_MAX_CHARS": 12_000,
                "READ_OUTLINE_OVER_LINES": 250,
                "REPO_MAP_MAX_FILES": 12,
                "REPO_MAP_MAX_CHARS": 5_500,
            },
        )

    def test_every_knob_exists_in_config_and_can_be_pinned(self) -> None:
        for tier in cap.TIERS:
            self.assertEqual(set(cap.TIER_KNOBS[tier]), set(cap.TIER_KNOBS["compact"]))
        for knob in cap.TIER_KNOBS["compact"]:
            with self.subTest(knob=knob):
                self.assertTrue(hasattr(config, knob))
                self.assertIn(knob, cap._KNOB_ENV)

    def test_compact_keeps_power_profile_budgets(self) -> None:
        # Same numbers config.py has always used with MAGENT_POWER_PROFILE=1.
        knobs = cap.knob_values("compact", {}, env={"MAGENT_POWER_PROFILE": "1"})
        self.assertEqual(
            (knobs["MAX_AGENT_ITERATIONS"], knobs["MAX_READ_TURN_ITERATIONS"], knobs["MAX_HARNESS_EDIT_ITERATIONS"]),
            (50, 24, 26),
        )
        self.assertTrue(knobs["COMPACT_SYSTEM_PROMPT"])
        self.assertEqual(cap.knob_values("standard", {}, env={"MAGENT_POWER_PROFILE": "1"})["MAX_AGENT_ITERATIONS"], 60)

    def test_tiers_never_touch_trust_gates(self) -> None:
        for tier, knobs in cap.TIER_KNOBS.items():
            for knob in knobs:
                with self.subTest(tier=tier, knob=knob):
                    self.assertNotIn("GATE", knob)
                    self.assertNotIn("READ_BEFORE", knob)

    def test_budgets_grow_with_tier(self) -> None:
        steps = [cap.TIER_KNOBS[t]["MAX_AGENT_ITERATIONS"] for t in cap.TIERS]
        self.assertEqual(steps, sorted(steps))

    def test_locked_knobs_are_skipped_and_harness_clamped(self) -> None:
        with patch.object(config, "MAX_AGENT_ITERATIONS", 30):
            values = cap.knob_values("large", {"MAX_AGENT_ITERATIONS": "MAGENT_MAX_AGENT_ITERATIONS"})
        self.assertNotIn("MAX_AGENT_ITERATIONS", values)
        self.assertEqual(values["MAX_HARNESS_EDIT_ITERATIONS"], 30)

    def test_locks_from_env_settings_and_profile(self) -> None:
        with patch("magent.core.user_settings.load_saved", return_value={"max_iterations": 20}):
            locked = cap.locked_knobs({"MAGENT_EDIT_ITERATION_CAP": "10", "MAGENT_TOOL_SCHEMA_COMPACT": ""})
            self.assertEqual(locked.get("MAX_HARNESS_EDIT_ITERATIONS"), "MAGENT_EDIT_ITERATION_CAP")
            self.assertEqual(locked.get("MAX_AGENT_ITERATIONS"), "/settings")
            self.assertNotIn("TOOL_SCHEMA_COMPACT", locked)  # empty env value = not set
            cap.lock("COMPACT_SYSTEM_PROMPT", "workspace profile")
            self.assertEqual(cap.locked_knobs({}).get("COMPACT_SYSTEM_PROMPT"), "workspace profile")

    def test_apply_sets_config_and_reports_sources(self) -> None:
        names = list(cap.TIER_KNOBS["compact"])
        saved = {n: getattr(config, n) for n in names}
        try:
            with (
                patch.dict("os.environ", {"MAGENT_POWER_PROFILE": ""}),
                patch.object(cap, "locked_knobs", return_value={"MAX_READ_TURN_ITERATIONS": "MAGENT_X"}),
            ):
                config.MAX_READ_TURN_ITERATIONS = 7
                cap.apply_capabilities(_cloud("claude-opus-5-6", kind="anthropic"))
                self.assertEqual(config.MAX_AGENT_ITERATIONS, 100)
                self.assertFalse(config.TOOL_SCHEMA_COMPACT)
                self.assertEqual(config.CONTEXT_LIMIT_CHARS, 0)
                self.assertEqual(config.MAX_READ_TURN_ITERATIONS, 7)
                knobs = cap.effective_knobs()
                self.assertEqual(knobs["MAX_AGENT_ITERATIONS"], (100, "tier frontier"))
                self.assertEqual(knobs["MAX_READ_TURN_ITERATIONS"], (7, "MAGENT_X"))
                # Switching back to a small model restores the compact values.
                cap.apply_capabilities(_local("qwen2.5-coder-7b"))
                self.assertEqual(config.MAX_AGENT_ITERATIONS, 40)
                self.assertTrue(config.COMPACT_SYSTEM_PROMPT)
        finally:
            for n, v in saved.items():
                setattr(config, n, v)

    def test_apply_for_model_reports_tier_change(self) -> None:
        with patch.object(cap, "apply_capabilities"), patch.object(cap, "current_capabilities") as cc:
            cc.return_value = _local("qwen2.5-coder-7b")
            self.assertEqual(cap.apply_for_model("m")[1], False)  # first call, compact: nothing new
            cap._current = cc.return_value
            cc.return_value = _cloud("claude-opus-5-6", kind="anthropic")
            self.assertEqual(cap.apply_for_model("m")[1], True)
        self.assertEqual(cap.apply_for_model(""), (None, False))


class NativeToolsTests(unittest.TestCase):
    def test_which_providers_are_native(self) -> None:
        from magent.providers.base import Provider

        self.assertTrue(cap.provider_has_native_tools(Provider(name="c", kind="anthropic")))
        self.assertTrue(
            cap.provider_has_native_tools(
                Provider(name="o", kind="openai-compatible", base_url="https://api.openai.com/v1")
            )
        )
        # Local servers (also vLLM on the LAN) keep heal + text parsing: their tool calls can be weak.
        for p in (
            Provider(name="l", kind="llama-server"),
            Provider(name="s", kind="lmstudio"),
            Provider(name="ol", kind="ollama"),
            Provider(name="v", kind="openai-compatible", base_url="http://192.168.1.5:8000/v1"),
        ):
            with self.subTest(kind=p.kind, url=p.base_url):
                self.assertFalse(cap.provider_has_native_tools(p))

    def test_native_provider_reply_text_is_not_parsed_into_tool_calls(self) -> None:
        from types import SimpleNamespace

        from magent.core.llm_structured_tools import apply_llama_tool_hardening
        from magent.providers.base import Provider

        schemas = [
            {
                "type": "function",
                "function": {
                    "name": "read_file",
                    "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
                },
            }
        ]
        text = 'Example call:\n```json\n{"name": "read_file", "arguments": {"path": "a.py"}}\n```'

        def run(provider: Provider):
            client = SimpleNamespace(_magent_provider=provider)
            msg = SimpleNamespace(content=text, tool_calls=[], role="assistant")
            return apply_llama_tool_hardening(msg, schemas, client=client)

        native_msg, outcome, _n, _p = run(Provider(name="c", kind="anthropic"))
        self.assertEqual(outcome, "unchanged")
        self.assertFalse(native_msg.tool_calls)
        with patch.object(config, "LLAMA_STRUCTURED_TOOLS", 1):
            _m, local_outcome, _n, _p = run(Provider(name="l", kind="llama-server"))
        self.assertEqual(local_outcome, "parsed_content")


class DoctorTierTests(unittest.TestCase):
    def tearDown(self) -> None:
        cap.clear_cache()

    def test_doctor_shows_tier_and_sources_without_cloud_calls(self) -> None:
        from magent.core import doctor
        from magent.providers.base import Provider

        claude = Provider(name="claude", kind="anthropic", model="claude-opus-5-6")
        with (
            patch("magent.providers.active_provider", return_value=claude),
            patch("magent.core.llm_limits.loaded_context_tokens") as live_ctx,
            patch.object(cap, "locked_knobs", return_value={"MAX_AGENT_ITERATIONS": "MAGENT_MAX_AGENT_ITERATIONS"}),
            patch.object(config, "MAX_AGENT_ITERATIONS", 30),
        ):
            detail, how = doctor._tier_check()
        live_ctx.assert_not_called()  # doctor never asks a cloud API
        self.assertIn("tier frontier", detail)
        self.assertIn("max_agent_iterations=30 [MAGENT_MAX_AGENT_ITERATIONS]", detail)
        self.assertIn("tool_schema_compact=off", detail)
        self.assertIn("MAGENT_MODEL_TIER", how)


class ContextCeilingTests(unittest.TestCase):
    @patch("magent.core.llm_limits.loaded_context_tokens", return_value=1_000_000)
    def test_no_ceiling_uses_real_window(self, _m: object) -> None:
        with patch.object(config, "CONTEXT_LIMIT_CHARS", 0):
            self.assertGreater(effective_context_char_limit("claude"), 1_000_000)
        with patch.object(config, "CONTEXT_LIMIT_CHARS", 120_000):
            self.assertEqual(effective_context_char_limit("claude"), 120_000)

    @patch("magent.core.llm_limits.loaded_context_tokens", return_value=None)
    def test_no_ceiling_unknown_window_stays_safe(self, _m: object) -> None:
        with patch.object(config, "CONTEXT_LIMIT_CHARS", 0):
            self.assertEqual(effective_context_char_limit("x"), UNKNOWN_CONTEXT_CHARS)


if __name__ == "__main__":
    unittest.main()
