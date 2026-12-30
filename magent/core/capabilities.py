# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Model capabilities and tiers (Phase 4): small models keep their guard rails, big ones are not held back.

``resolve()`` is a pure function over what is known about the model in use:

1. live provider facts (kind, local or cloud, context window),
2. GGUF metadata of the local model file (size label, trained context, experts),
3. the model id itself (``30B-A3B``, ``8x7b``, known cloud families),
4. hardware (only for a local server on this machine: a big model on a small GPU still runs slowly),
5. user pins: ``MAGENT_MODEL_TIER``; ``MAGENT_LOW_MEMORY`` pins ``compact``.

``MAGENT_POWER_PROFILE`` keeps its pre-Phase-4 meaning (more RAM → bigger llama context, 50 steps): it
describes the machine, not the model, so it does not raise the tier; the compact tier uses its step budgets.

``apply_for_model()`` writes the tier's knob values into ``magent.config`` — except knobs the user set
(``MAGENT_*`` env, which includes ``config.toml [env]``; a saved ``/settings`` value; the workspace profile).
Trust gates are not knobs here: they stay on for every tier.
"""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from magent import config

TIERS = ("compact", "standard", "large", "frontier")
_TIER_RANK = {t: i for i, t in enumerate(TIERS)}

# Local models below this much GPU memory run with experts / layers on the CPU: keep prompts small and fast.
SMALL_GPU_MIB = 12 * 1024
SMALL_CONTEXT_TOKENS = 32_768

# Tier → knob values. ``compact`` is exactly the pre-Phase-4 default, so small setups behave as before.
# CONTEXT_LIMIT_CHARS 0 = no fixed ceiling: the history budget comes from the real context window alone.
TIER_KNOBS: dict[str, dict[str, Any]] = {
    "compact": {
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
    "standard": {
        "TOOL_SCHEMA_COMPACT": True,
        "COMPACT_SYSTEM_PROMPT": False,
        "MAX_AGENT_ITERATIONS": 60,
        "MAX_HARNESS_EDIT_ITERATIONS": 40,
        "MAX_READ_TURN_ITERATIONS": 28,
        "MAX_EDIT_LINES_PER_FILE_PER_TURN": 400,
        "CONTEXT_LIMIT_CHARS": 120_000,
        "EDIT_STRATEGY_PIVOT_AT": 22,
        "TOOL_READ_FILE_MAX_CHARS": 20_000,
        "READ_OUTLINE_OVER_LINES": 400,
        "REPO_MAP_MAX_FILES": 20,
        "REPO_MAP_MAX_CHARS": 9_000,
    },
    "large": {
        "TOOL_SCHEMA_COMPACT": False,
        "COMPACT_SYSTEM_PROMPT": False,
        "MAX_AGENT_ITERATIONS": 100,
        "MAX_HARNESS_EDIT_ITERATIONS": 70,
        "MAX_READ_TURN_ITERATIONS": 40,
        "MAX_EDIT_LINES_PER_FILE_PER_TURN": 0,
        "CONTEXT_LIMIT_CHARS": 0,
        # Nudges: a strong model may explore longer before its first edit without being pushed.
        "EDIT_STRATEGY_PIVOT_AT": 35,
        "TOOL_READ_FILE_MAX_CHARS": 40_000,
        "READ_OUTLINE_OVER_LINES": 800,
        "REPO_MAP_MAX_FILES": 40,
        "REPO_MAP_MAX_CHARS": 20_000,
    },
}
TIER_KNOBS["frontier"] = dict(TIER_KNOBS["large"])

# Knob → env vars that pin it (any of them set = the user decided).
_KNOB_ENV: dict[str, tuple[str, ...]] = {
    "TOOL_SCHEMA_COMPACT": ("MAGENT_TOOL_SCHEMA_COMPACT",),
    "COMPACT_SYSTEM_PROMPT": ("MAGENT_COMPACT_SYSTEM_PROMPT",),
    "MAX_AGENT_ITERATIONS": ("MAGENT_MAX_AGENT_ITERATIONS",),
    "MAX_HARNESS_EDIT_ITERATIONS": ("MAGENT_MAX_HARNESS_EDIT_ITERATIONS", "MAGENT_EDIT_ITERATION_CAP"),
    "MAX_READ_TURN_ITERATIONS": ("MAGENT_MAX_READ_TURN_ITERATIONS",),
    "MAX_EDIT_LINES_PER_FILE_PER_TURN": ("MAGENT_MAX_EDIT_LINES_PER_FILE_PER_TURN",),
    "CONTEXT_LIMIT_CHARS": ("MAGENT_CONTEXT_LIMIT_CHARS",),
    "EDIT_STRATEGY_PIVOT_AT": ("MAGENT_EDIT_STRATEGY_PIVOT_AT",),
    "TOOL_READ_FILE_MAX_CHARS": ("MAGENT_READ_FILE_MAX_CHARS",),
    "READ_OUTLINE_OVER_LINES": ("MAGENT_READ_OUTLINE_OVER_LINES",),
    "REPO_MAP_MAX_FILES": ("MAGENT_REPO_MAP_MAX_FILES",),
    "REPO_MAP_MAX_CHARS": ("MAGENT_REPO_MAP_MAX_CHARS",),
}

# Cloud model families that are frontier-class whatever their (unpublished) size.
_FRONTIER_RE = re.compile(
    r"(claude|gpt-4o|gpt-4\.1|gpt-5|(^|[/:])o[134](-|$)|gemini|grok-[3-9]|kimi-k2|qwen3?-max)"
)
_LARGE_CLOUD_RE = re.compile(r"(deepseek-(v3|r1|chat|reasoner)|llama-?3\.[13]-405b|mistral-large|glm-4\.[5-9])")
_VISION_RE = re.compile(r"(vl\b|-vl|vision|llava|pixtral|gemma-?3(?!n)|claude|gpt-4o|gpt-5|gemini|minicpm-v)")
_REASONING_RE = re.compile(r"((^|[/:])o[134](-|$)|gpt-5|reasoner|deepseek-r1|-thinking|qwq)")

_TRUTHY = ("1", "true", "yes", "on")


def _truthy(val: str | None, extra: tuple[str, ...] = ()) -> bool:
    return (val or "").strip().lower() in _TRUTHY + extra


@dataclass(frozen=True)
class ModelCapabilities:
    model_id: str
    tier: str
    tier_reason: str
    context_window: int | None = None
    params_b: float | None = None  # total parameters, billions
    active_params_b: float | None = None  # MoE: active per token
    tool_calling: str = "local"  # "native" (provider API) | "local" (chat template + mAgent heal/repair)
    vision: bool = False
    thinking: str = "none"  # "none" | "template" (chat-template toggle) | "anthropic" | "reasoning"
    sources: dict[str, str] = field(default_factory=dict, compare=False)

    def summary(self) -> str:
        bits = [f"tier {self.tier} ({self.tier_reason})"]
        if self.params_b:
            size = f"{self.params_b:g}B"
            if self.active_params_b:
                size += f"-A{self.active_params_b:g}B"
            bits.append(size)
        if self.context_window:
            bits.append(f"ctx {self.context_window:,}")
        bits.append(f"tools {self.tool_calling}")
        if self.vision:
            bits.append("vision")
        if self.thinking != "none":
            bits.append(f"thinking {self.thinking}")
        return ", ".join(bits)


# --- pure parsing ------------------------------------------------------------------------------------------


def parse_param_count(text: str) -> tuple[float | None, float | None]:
    """(total, active) billions from a model id, file name or GGUF size label: ``30B-A3B``, ``8x7b``, ``7b``."""
    low = (text or "").lower()
    if not low:
        return None, None
    active = None
    m = re.search(r"(?<![a-z0-9.])a(\d+(?:\.\d+)?)b(?![a-z0-9])", low)
    if m:
        active = float(m.group(1))
    experts = re.search(r"(?<![a-z0-9.])(\d+)x(\d+(?:\.\d+)?)b(?![a-z0-9])", low)
    if experts:
        return float(experts.group(1)) * float(experts.group(2)), active
    sizes = [float(s) for s in re.findall(r"(?<![a-z0-9.])(\d+(?:\.\d+)?)b(?![a-z0-9])", low)]
    if not sizes:
        return None, active
    return max(sizes), active


def gguf_facts(meta: dict[str, Any] | None) -> dict[str, Any]:
    """Size, trained context and expert count from GGUF metadata (keys are per architecture)."""
    if not meta:
        return {}
    out: dict[str, Any] = {}
    arch = str(meta.get("general.architecture") or "")
    label = str(meta.get("general.size_label") or "")
    total, active = parse_param_count(label)
    if total is None:
        count = meta.get("general.parameter_count")
        if isinstance(count, int) and count > 0:
            total = round(count / 1e9, 1)
    if total is None:
        total, active2 = parse_param_count(str(meta.get("general.name") or ""))
        active = active or active2
    if total is not None:
        out["params_b"] = total
    if active is not None:
        out["active_params_b"] = active
    if arch:
        ctx = meta.get(f"{arch}.context_length")
        if isinstance(ctx, int) and ctx > 0:
            out["trained_context"] = ctx
        experts = meta.get(f"{arch}.expert_count")
        if isinstance(experts, int) and experts > 1:
            out["experts"] = experts
    return out


def llama_ctx_arg(args: str) -> int | None:
    """``-c N`` / ``--ctx-size N`` / ``--ctx-size=N`` from llama-server arguments (0 = model default → None)."""
    from magent.core.llama_oom import ctx_from_args

    return ctx_from_args(args)


def _gpu_mib(hardware: Any) -> int:
    """Largest memory a GPU can use (dedicated VRAM, or the Metal share of unified memory)."""
    gpus = getattr(hardware, "gpus", ()) or ()
    return max((int(getattr(g, "vram_mib", 0) or 0) for g in gpus), default=0)


def resolve(
    model_id: str,
    *,
    provider_kind: str,
    local: bool,
    same_machine: bool,
    context_window: int | None = None,
    gguf_meta: dict[str, Any] | None = None,
    hardware: Any = None,
    adaptive_thinking: bool = False,
    env: dict[str, str] | None = None,
    context_source: str = "provider",
) -> ModelCapabilities:
    """Capabilities and tier from known facts. No I/O."""
    env = os.environ if env is None else env
    mid = (model_id or "").strip()
    low = mid.lower()
    sources: dict[str, str] = {}

    facts = gguf_facts(gguf_meta)
    params, active = facts.get("params_b"), facts.get("active_params_b")
    if params is not None:
        sources["params"] = "gguf"
    else:
        params, active = parse_param_count(mid)
        if params is not None:
            sources["params"] = "model id"

    ctx = context_window
    if ctx:
        sources["context"] = context_source
    elif facts.get("trained_context"):
        ctx = facts["trained_context"]
        sources["context"] = "gguf (trained)"

    native_tools = provider_kind == "anthropic" or (provider_kind == "openai-compatible" and not local)
    tool_calling = "native" if native_tools else "local"
    vision = provider_kind == "anthropic" or bool(_VISION_RE.search(low))
    if provider_kind == "anthropic":
        thinking = "anthropic"
    elif adaptive_thinking:
        thinking = "template"
    elif _REASONING_RE.search(low):
        thinking = "reasoning"
    else:
        thinking = "none"

    # Tier from the model alone.
    if provider_kind == "anthropic" or (not local and _FRONTIER_RE.search(low)):
        tier, reason = "frontier", "frontier model family"
    elif not local and _LARGE_CLOUD_RE.search(low):
        tier, reason = "large", "large cloud model family"
    elif params is not None:
        if params >= 60:
            tier = "large"
        elif params >= 20:
            tier = "standard"
        else:
            tier = "compact"
        reason = f"{params:g}B parameters"
    elif local:
        tier, reason = "compact", "local model of unknown size"
    else:
        tier, reason = "standard", "cloud model of unknown size"

    # Limits that pull a model down: short context, or a local server on a small GPU (speed).
    if tier != "frontier" and ctx and ctx < SMALL_CONTEXT_TOKENS and tier != "compact":
        tier, reason = "compact", f"context {ctx:,} < {SMALL_CONTEXT_TOKENS:,} tokens"
    if same_machine and hardware is not None and _TIER_RANK[tier] > _TIER_RANK["compact"]:
        gpu = _gpu_mib(hardware)
        if gpu < SMALL_GPU_MIB:
            tier = "compact"
            reason = f"local model on {gpu // 1024} GB GPU memory" if gpu else "local model without a GPU"

    # User pins win.
    pinned = (env.get("MAGENT_MODEL_TIER") or "").strip().lower()
    if pinned in TIERS:
        tier, reason = pinned, "MAGENT_MODEL_TIER"
    elif _truthy(env.get("MAGENT_LOW_MEMORY"), ("low",)):
        tier, reason = "compact", "MAGENT_LOW_MEMORY"

    return ModelCapabilities(
        model_id=mid,
        tier=tier,
        tier_reason=reason,
        context_window=ctx,
        params_b=params,
        active_params_b=active,
        tool_calling=tool_calling,
        vision=vision,
        thinking=thinking,
        sources=sources,
    )


def tier_knobs(tier: str, env: dict[str, str] | None = None) -> dict[str, Any]:
    """Knob values of ``tier``; on ``compact`` the power profile keeps its larger step budgets (as in config)."""
    env = os.environ if env is None else env
    knobs = dict(TIER_KNOBS[tier])
    if tier == "compact" and _truthy(env.get("MAGENT_POWER_PROFILE"), ("high", "max")):
        knobs["MAX_AGENT_ITERATIONS"] = 50
        knobs["MAX_READ_TURN_ITERATIONS"] = 24
    return knobs


def knob_values(tier: str, locked: dict[str, str], env: dict[str, str] | None = None) -> dict[str, Any]:
    """Values the tier sets: every unlocked knob. The harness edit budget never exceeds the step budget."""
    values = {k: v for k, v in tier_knobs(tier, env).items() if k not in locked}
    if "MAX_HARNESS_EDIT_ITERATIONS" in values:
        steps = values.get("MAX_AGENT_ITERATIONS", getattr(config, "MAX_AGENT_ITERATIONS", 40))
        values["MAX_HARNESS_EDIT_ITERATIONS"] = min(values["MAX_HARNESS_EDIT_ITERATIONS"], int(steps))
    return values


# --- locks: knobs the user decided ----------------------------------------------------------------------

_locks: dict[str, str] = {}
_lock = threading.Lock()


def lock(knob: str, source: str) -> None:
    """Record that ``knob`` was set by the user (workspace profile, /settings ...): tiers leave it alone."""
    with _lock:
        _locks[knob] = source


def locked_knobs(env: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ if env is None else env
    out: dict[str, str] = {}
    for knob, names in _KNOB_ENV.items():
        for name in names:
            if str(env.get(name, "")).strip():
                out[knob] = name
                break
    try:
        from magent.core.user_settings import SETTING_REGISTRY, load_saved

        saved = load_saved()
        for spec in SETTING_REGISTRY:
            if spec.config_name in _KNOB_ENV and spec.key in saved:
                out.setdefault(spec.config_name, "/settings")
    except Exception:
        pass
    with _lock:
        for knob, source in _locks.items():
            out.setdefault(knob, source)
    return out


# --- live wiring ----------------------------------------------------------------------------------------

_cache: dict[tuple, ModelCapabilities] = {}
_gguf_cache: dict[tuple[str, int], dict[str, Any]] = {}
_hardware: Any = None
_hardware_probed = False
_applied: dict[str, tuple[Any, str]] = {}
_current: ModelCapabilities | None = None


def _same_machine(base_url: str) -> bool:
    host = (urlparse(base_url).hostname or "").lower() if base_url else ""
    return host in ("", "localhost", "127.0.0.1", "::1")


def _gguf_meta(path: Path) -> dict[str, Any] | None:
    try:
        key = (str(path.resolve()), path.stat().st_mtime_ns)
    except OSError:
        return None
    if key in _gguf_cache:
        return _gguf_cache[key]
    try:
        from magent.security.gguf_metadata import read_gguf_metadata

        meta = read_gguf_metadata(path)
    except Exception:
        meta = {}
    # Keep only small scalar values (the tokenizer arrays are large).
    slim = {k: v for k, v in meta.items() if not isinstance(v, list)}
    _gguf_cache[key] = slim
    return slim


def _probe_hardware() -> Any:
    global _hardware, _hardware_probed
    if not _hardware_probed:
        _hardware_probed = True
        try:
            from magent.platform.hardware import probe

            _hardware = probe()
        except Exception:
            _hardware = None
    return _hardware


def current_capabilities(model_id: str, *, cloud_lookup: bool = True) -> ModelCapabilities:
    """Capabilities of ``model_id`` on the active provider (cached per model, provider and context).

    ``cloud_lookup=False``: do not ask a cloud provider for the context window (``magent doctor`` stays
    offline apart from local servers).
    """
    from magent.core.llm_limits import loaded_context_tokens
    from magent.core.model_profiles import adaptive_thinking_profile

    provider = None
    try:
        from magent.providers import active_provider

        provider = active_provider()
    except Exception:
        provider = None
    if provider is not None:
        kind, local, base_url = provider.kind, provider.is_local, provider.base_url
    else:
        kind = "llama-server" if config.LLAMA_SERVER_ENABLED else "lmstudio"
        local, base_url = True, ""
    if not base_url and kind in ("llama-server", "lmstudio"):
        base_url = str(getattr(config, "LM_STUDIO_HOST", "") or "")
    same_machine = local and kind in ("llama-server", "lmstudio", "ollama") and _same_machine(base_url)

    ctx = None
    if cloud_lookup or local:
        try:
            ctx = loaded_context_tokens(model_id)
        except Exception:
            ctx = None
    ctx_source = "provider"
    if not ctx and kind == "llama-server" and config.LLAMA_SERVER_ENABLED:
        # Server not up yet: the window it will get is its -c argument, not the model's trained context.
        ctx = llama_ctx_arg(str(getattr(config, "LLAMA_SERVER_ARGS", "") or ""))
        ctx_source = "llama args"
    key = (model_id, kind, base_url, local, ctx)
    if key in _cache:
        return _cache[key]

    meta = None
    if kind == "llama-server" and config.LLAMA_SERVER_ENABLED:
        try:
            from magent.core.llama_server import coder_model_path

            meta = _gguf_meta(coder_model_path())
        except Exception:
            meta = None
    caps = resolve(
        model_id,
        provider_kind=kind,
        local=local,
        same_machine=same_machine,
        context_window=ctx,
        gguf_meta=meta,
        hardware=_probe_hardware() if same_machine else None,
        adaptive_thinking=adaptive_thinking_profile(model_id) is not None,
        context_source=ctx_source,
    )
    _cache[key] = caps
    return caps


def planned_knobs(caps: ModelCapabilities) -> dict[str, tuple[Any, str]]:
    """Knob → (value, source) this tier gives, without changing ``config`` (doctor uses this)."""
    locked = locked_knobs()
    plan = {knob: (value, f"tier {caps.tier}") for knob, value in knob_values(caps.tier, locked).items()}
    for knob, source in locked.items():
        plan[knob] = (getattr(config, knob, None), source)
    return plan


def apply_capabilities(caps: ModelCapabilities) -> None:
    """Write the tier's knob values into ``config`` (locked knobs untouched) and remember why."""
    global _current
    applied = planned_knobs(caps)
    for knob, (value, source) in applied.items():
        if source.startswith("tier "):
            setattr(config, knob, value)
    with _lock:
        _applied.clear()
        _applied.update(applied)
    _current = caps


def apply_for_model(model_id: str) -> tuple[ModelCapabilities | None, bool]:
    """Resolve and apply; returns (capabilities, tier changed since the last call). Never raises."""
    if not model_id:
        return None, False
    previous = _current.tier if _current is not None else None
    try:
        caps = current_capabilities(model_id)
        apply_capabilities(caps)
    except Exception:
        return None, False
    # First call: only a non-default tier is news (compact is how mAgent always behaved).
    changed = caps.tier != "compact" if previous is None else previous != caps.tier
    return caps, changed


def provider_has_native_tools(provider: Any) -> bool:
    """The provider's API returns well-formed tool calls (Claude, cloud OpenAI-compatible services).

    For these mAgent skips local tool-call repair: parsing tool JSON out of reply text could turn an example
    in an answer into a real tool call, and heal/structured retry fix weaknesses these APIs do not have.
    """
    kind = getattr(provider, "kind", "")
    return kind == "anthropic" or (kind == "openai-compatible" and not getattr(provider, "is_local", True))


def current() -> ModelCapabilities | None:
    return _current


def effective_knobs() -> dict[str, tuple[Any, str]]:
    """Knob → (value, source) as last applied, for /status and doctor."""
    with _lock:
        return dict(_applied)


def clear_cache() -> None:
    global _hardware, _hardware_probed, _current
    _cache.clear()
    _gguf_cache.clear()
    _hardware, _hardware_probed, _current = None, False, None
    with _lock:
        _applied.clear()
        _locks.clear()
