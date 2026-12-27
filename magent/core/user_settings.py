# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""UI-persisted overrides for config flags (no hand-editing config.py)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from magent import config


@dataclass(frozen=True)
class SettingSpec:
    key: str
    config_name: str
    kind: Literal["bool", "int"]
    label: str
    category: str
    int_choices: tuple[int, ...] = ()
    hint: str = ""


SETTINGS_FILE = config.AGENT_STATE_DIR / "ui_settings.json"

SETTING_REGISTRY: list[SettingSpec] = [
    # Trust / gates
    SettingSpec("syntax_gate", "SYNTAX_GATE_ENABLED", "bool", "Syntax", "Trust gates"),
    SettingSpec(
        "syntax_strict_unknown",
        "SYNTAX_GATE_STRICT_UNKNOWN",
        "bool",
        "Strict (unknown types)",
        "Trust gates",
    ),
    SettingSpec("delivery_gate", "DELIVERY_GATE_ENABLED", "bool", "Delivery", "Trust gates"),
    SettingSpec("read_before_edit", "READ_BEFORE_EDIT_ENABLED", "bool", "Read before edit", "Trust gates"),
    SettingSpec(
        "read_before_peek",
        "READ_BEFORE_EDIT_AUTO_PEEK",
        "bool",
        "Auto-peek on block",
        "Trust gates",
        hint="Show file lines when edit blocked without read",
    ),
    SettingSpec(
        "read_before_auto_satisfy",
        "READ_BEFORE_EDIT_AUTO_SATISFY",
        "bool",
        "Auto-satisfy read gate",
        "Trust gates",
        hint="Register disk read and apply edit when model skipped read_file",
    ),
    SettingSpec(
        "read_before_prefetch",
        "READ_BEFORE_EDIT_PREFETCH_NAMED",
        "bool",
        "Prefetch named paths",
        "Trust gates",
        hint="Pre-register files the user named in their message",
    ),
    SettingSpec(
        "read_before_create",
        "READ_BEFORE_EDIT_ALLOW_CREATE",
        "bool",
        "New file w/o read",
        "Trust gates",
    ),
    SettingSpec(
        "read_before_complete",
        "READ_BEFORE_EDIT_GATE_ON_COMPLETE",
        "bool",
        "Must read at end",
        "Trust gates",
    ),
    SettingSpec("work_claim_gate", "WORK_CLAIM_GATE_ENABLED", "bool", "Work claim", "Trust gates"),
    SettingSpec("target_file_gate", "TARGET_FILE_GATE_ENABLED", "bool", "Target files", "Trust gates"),
    SettingSpec("typecheck_gate", "TYPECHECK_GATE_ENABLED", "bool", "Typecheck", "Trust gates"),
    SettingSpec("eslint_gate", "ESLINT_GATE_ENABLED", "bool", "ESLint", "Trust gates"),
    SettingSpec("edit_preview", "EDIT_PREVIEW_ENABLED", "bool", "Edit preview", "Trust gates"),
    SettingSpec("verify_gate", "VERIFY_GATE_ENABLED", "bool", "verify.yaml", "Trust gates"),
    SettingSpec(
        "verify_skip_no_full",
        "VERIFY_GATE_SKIP_WITHOUT_FULL",
        "bool",
        "Skip w/o FULL",
        "Trust gates",
    ),
    SettingSpec(
        "prompt_full_shell",
        "PROMPT_FOR_FULL_SHELL",
        "bool",
        "FULL shell prompt",
        "Trust gates",
    ),
    SettingSpec(
        "max_iterations",
        "MAX_AGENT_ITERATIONS",
        "int",
        "Steps / turn",
        "Trust gates",
        int_choices=(15, 20, 30, 40, 50, 60),
    ),
    SettingSpec(
        "syntax_retries",
        "SYNTAX_GATE_MAX_RETRIES",
        "int",
        "Syntax retries",
        "Trust gates",
        int_choices=(0, 1, 2, 3, 4, 5),
    ),
    # Web smoke (web search is the internet switch: /internet, security/internet.py)
    SettingSpec("web_smoke", "BUILTIN_WEB_SMOKE_ENABLED", "bool", "Enabled", "Web smoke"),
    SettingSpec(
        "smoke_skip_missing",
        "BUILTIN_WEB_SMOKE_SKIP_UNAVAILABLE",
        "bool",
        "Skip w/o Playwright",
        "Web smoke",
    ),
    SettingSpec("smoke_screenshots", "BUILTIN_WEB_SMOKE_SCREENSHOTS", "bool", "Screenshots", "Web smoke"),
    SettingSpec("smoke_dom_layout", "BUILTIN_WEB_SMOKE_DOM_LAYOUT", "bool", "DOM layout", "Web smoke"),
    SettingSpec("smoke_contrast", "BUILTIN_WEB_SMOKE_CONTRAST", "bool", "Contrast", "Web smoke"),
    SettingSpec(
        "smoke_theme_toggle",
        "BUILTIN_WEB_SMOKE_THEME_TOGGLE",
        "bool",
        "Dark theme smoke",
        "Web smoke",
        hint="Clicks #theme-toggle; off while you work on charts/features",
    ),
    SettingSpec("smoke_vision", "BUILTIN_WEB_SMOKE_VISION_REVIEW", "bool", "Vision QA", "Web smoke"),
    SettingSpec(
        "smoke_vision_skip_non_vlm",
        "BUILTIN_WEB_SMOKE_VISION_SKIP_NON_VLM",
        "bool",
        "Skip non-VLM",
        "Web smoke",
    ),
    SettingSpec(
        "smoke_vision_required",
        "BUILTIN_WEB_SMOKE_VISION_REQUIRED_ON_WEB_EDIT",
        "bool",
        "Require VLM",
        "Web smoke",
        hint="Off for 4GB GPU",
    ),
    SettingSpec(
        "smoke_vision_on_edit",
        "BUILTIN_WEB_SMOKE_VISION_ON_WEB_EDIT",
        "bool",
        "Vision on web edit",
        "Web smoke",
    ),
    SettingSpec("smoke_ask_fix", "SMOKE_GATE_ASK_BEFORE_FIX", "bool", "Ask before fix", "Web smoke"),
    SettingSpec("smoke_scope_strict", "SMOKE_GATE_SCOPE_STRICT", "bool", "Strict auto-fix", "Web smoke"),
    SettingSpec(
        "smoke_autofix",
        "BUILTIN_WEB_SMOKE_AUTOFIX",
        "bool",
        "CSS autofix",
        "Web smoke",
        hint="Safe h1/body patches before LLM smoke loop",
    ),
    SettingSpec(
        "smoke_step_bonus",
        "WEB_SMOKE_STEP_BONUS_ITERATIONS",
        "int",
        "Step bonus",
        "Web smoke",
        int_choices=(0, 6, 12, 20),
        hint="Extra steps when smoke blocks at turn limit",
    ),
    SettingSpec(
        "smoke_fix_iters",
        "MAX_SMOKE_FIX_ITERATIONS",
        "int",
        "Smokefix steps",
        "Web smoke",
        int_choices=(8, 12, 16, 24),
    ),
    SettingSpec(
        "web_repair_iters",
        "MAX_WEB_REPAIR_ITERATIONS",
        "int",
        "Web repair steps",
        "Trust gates",
        int_choices=(16, 20, 28, 36),
    ),
    SettingSpec(
        "vision_max_edge",
        "BUILTIN_WEB_SMOKE_VISION_MAX_EDGE",
        "int",
        "Vision PNG px",
        "Web smoke",
        int_choices=(640, 960, 1280),
    ),
    SettingSpec(
        "auto_analyze_start",
        "AUTO_ANALYZE_ON_START",
        "bool",
        "Analyze on start",
        "LLM",
        hint="Slow on first open — use /project analyze instead",
    ),
    # LLM (experimental / local GPU)
    SettingSpec(
        "model_profiles",
        "MODEL_PROFILES_ENABLED",
        "bool",
        "Model profiles",
        "LLM",
        hint="Qwen/Gemma prompt add-ons",
    ),
    SettingSpec(
        "adaptive_thinking",
        "ADAPTIVE_THINKING_ENABLED",
        "bool",
        "Adaptive thinking",
        "LLM",
        hint="Qwen4: think only on plan/recovery steps",
    ),
    SettingSpec(
        "edit_file_relaxed",
        "EDIT_FILE_RELAXED_MATCH",
        "bool",
        "Relaxed edit_file",
        "LLM",
        hint="Whitespace-tolerant old_string",
    ),
    SettingSpec(
        "json_tools_experimental",
        "LLM_JSON_TOOLS_EXPERIMENTAL",
        "bool",
        "Strict tool JSON",
        "LLM",
        hint="Experimental — LM Studio may ignore",
    ),
    SettingSpec(
        "llama_structured_tools",
        "LLAMA_STRUCTURED_TOOLS",
        "int",
        "Llama tool repair",
        "LLM",
        hint="0 off 1 parse 2 json_schema+GBNF retry",
        int_choices=(0, 1, 2, 3),
    ),
    # Chat / UI
    SettingSpec("edit_diff", "SHOW_EDIT_DIFF_ON_SAVE", "bool", "Edit diffs", "Chat & UI"),
    SettingSpec(
        "stream_verbose",
        "STREAM_VERBOSE",
        "bool",
        "Verbose stream",
        "Chat & UI",
        hint="Fuller model text in activity log (/verbose)",
    ),
    SettingSpec("stream_tokens", "LLM_SHOW_STREAM_TOKENS", "bool", "Token stats", "Chat & UI"),
    SettingSpec("llm_stream", "LLM_STREAM_RESPONSE", "bool", "Stream replies", "Chat & UI"),
    SettingSpec("busy_prompt_dialog", "PROMPT_BUSY_CHOICE_DIALOG", "bool", "Busy queue dialog", "Chat & UI"),
    SettingSpec("shell_confirm", "SHELL_CONFIRM_EVERY", "bool", "Confirm shell", "Chat & UI"),
    SettingSpec("web_prompt_rules", "SYSTEM_PROMPT_WEB_RULES", "bool", "Web prompt rules", "Chat & UI"),
    # MCP
    SettingSpec("mcp_enabled", "MCP_ENABLED", "bool", "MCP servers", "MCP", hint="Manage with /mcp"),
    SettingSpec(
        "mcp_confirm",
        "MCP_CONFIRM",
        "bool",
        "Confirm MCP tools",
        "MCP",
        hint="Ask before each MCP tool call unless that tool is approved",
    ),
    # Skills
    SettingSpec(
        "anthropic_skills",
        "ANTHROPIC_SKILLS",
        "bool",
        "Anthropic skills",
        "Skills",
        hint="Offer Anthropic's public skills when a request fits one (/skills)",
    ),
    SettingSpec(
        "anthropic_skills_auto_approve",
        "ANTHROPIC_SKILLS_AUTO_APPROVE",
        "bool",
        "Use without asking",
        "Skills",
        hint="Use every fitting Anthropic skill without asking (off: ask, or Always per skill)",
    ),
]

_CONFIG_DEFAULTS: dict[str, Any] = {
    s.config_name: getattr(config, s.config_name) for s in SETTING_REGISTRY
}

# Persisted /settings values must not override explicit MAGENT_* env (setx, power profile).
_ENV_WINS_FOR_SETTING_KEY: dict[str, str] = {
    "max_iterations": "MAGENT_MAX_AGENT_ITERATIONS",
    "mcp_enabled": "MAGENT_MCP",
    "mcp_confirm": "MAGENT_MCP_CONFIRM",
    "anthropic_skills": "MAGENT_ANTHROPIC_SKILLS",
    "anthropic_skills_auto_approve": "MAGENT_ANTHROPIC_SKILLS_AUTO_APPROVE",
}


def reset_to_defaults() -> None:
    for spec in SETTING_REGISTRY:
        setattr(config, spec.config_name, _CONFIG_DEFAULTS[spec.config_name])
    if SETTINGS_FILE.is_file():
        SETTINGS_FILE.unlink(missing_ok=True)


def _spec_by_key() -> dict[str, SettingSpec]:
    return {s.key: s for s in SETTING_REGISTRY}


def _spec_by_config() -> dict[str, SettingSpec]:
    return {s.config_name: s for s in SETTING_REGISTRY}


def load_saved() -> dict[str, Any]:
    if not SETTINGS_FILE.is_file():
        return {}
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def load_and_apply() -> None:
    """Apply saved UI settings on startup (after config module loaded from env)."""
    saved = load_saved()
    by_key = _spec_by_key()
    for key, value in saved.items():
        spec = by_key.get(key)
        if not spec:
            continue
        env_name = _ENV_WINS_FOR_SETTING_KEY.get(key)
        if env_name and os.environ.get(env_name, "").strip():
            continue
        try:
            _apply_value(spec, value)
        except (TypeError, ValueError):
            continue


def get_value(spec: SettingSpec) -> bool | int:
    return getattr(config, spec.config_name)


def set_value(spec: SettingSpec, value: bool | int) -> None:
    _apply_value(spec, value)
    saved = load_saved()
    saved[spec.key] = value
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(saved, indent=2), encoding="utf-8")


def _apply_value(spec: SettingSpec, value: Any) -> None:
    if spec.kind == "bool":
        coerced = bool(value)
    elif spec.kind == "int":
        coerced = int(value)
        if spec.int_choices and coerced not in spec.int_choices:
            coerced = min(spec.int_choices, key=lambda c: abs(c - coerced))
    else:
        raise TypeError(spec.kind)
    setattr(config, spec.config_name, coerced)


def categories() -> list[str]:
    seen: list[str] = []
    for s in SETTING_REGISTRY:
        if s.category not in seen:
            seen.append(s.category)
    return seen


def specs_for_category(category: str) -> list[SettingSpec]:
    return [s for s in SETTING_REGISTRY if s.category == category]