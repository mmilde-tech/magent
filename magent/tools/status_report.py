# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Lines for /status v2 — trust gates + vision hints."""

from __future__ import annotations

from pathlib import Path

from magent import config
from magent.core.turn_completion import TurnTrustReport
from magent.core.turn_mode import TurnModeReport
from magent.core.vision import model_supports_vision
from magent.memory.project_rules import RULE_CANDIDATES


def figma_line() -> str:
    from magent.core.figma_config import figma_install_issue, figma_root, figma_tools_enabled

    if not figma_tools_enabled():
        raw = __import__("os").environ.get("MAGENT_FIGMA_ROOT", "").strip()
        if raw:
            return f"Figma tools: off or invalid ({figma_install_issue() or 'check MAGENT_FIGMA_ROOT'})"
        return "Figma tools: off (set MAGENT_FIGMA_ROOT to opencode-figma path)"
    issue = figma_install_issue()
    if issue:
        return f"Figma tools: misconfigured — {issue}"
    root = figma_root()
    from magent.core.figma_catalog import load_catalog

    cat = load_catalog()
    if cat is None:
        return f"Figma tools: on ({root})"
    if not cat.from_plugin:
        return f"Figma tools: on ({root}) — plugin tool list unreadable, using {len(cat.tools)} built-in ({cat.error[:120]})"
    return f"Figma tools: on ({root}) — {len(cat.tools)} plugin tools" + (f", v{cat.version}" if cat.version else "")


def model_tier_lines() -> list[str]:
    """Model tier and the budgets it set, each with its source (tier / env var / /settings / profile)."""
    from magent.core.capabilities import current, effective_knobs

    caps = current()
    if caps is None:
        return []
    lines = [f"Model: {caps.summary()}"]
    for knob, (value, source) in sorted(effective_knobs().items()):
        shown = "off" if value in (0, False) else "on" if value is True else value
        lines.append(f"  {knob.lower()}: {shown} ({source})")
    return lines


def trust_config_lines() -> list[str]:
    lines = [
        figma_line(),
        f"Syntax gate: {'on' if config.SYNTAX_GATE_ENABLED else 'off'}",
        f"Typecheck gate (tsc): {'on' if config.TYPECHECK_GATE_ENABLED else 'off'}",
        f"ESLint in syntax gate: {'on' if config.ESLINT_GATE_ENABLED else 'off'}",
        f"Edit preview before write: {'on' if config.EDIT_PREVIEW_ENABLED else 'off'}",
        f"Delivery gate: {'on' if config.DELIVERY_GATE_ENABLED else 'off'}",
        f"Read-before-edit: {'on' if config.READ_BEFORE_EDIT_ENABLED else 'off'}",
        f"Web smoke: {'on' if config.BUILTIN_WEB_SMOKE_ENABLED else 'off'}",
        f"Runtime verify gate: {'on' if config.RUNTIME_VERIFY_GATE_ENABLED else 'off'}",
        (
            "Vision required on web edit: "
            + (
                "yes"
                if config.BUILTIN_WEB_SMOKE_VISION_REQUIRED_ON_WEB_EDIT
                else "no (4GB-friendly)"
            )
        ),
        f"Model trust audit: {'on' if config.MODEL_TRUST_ENABLED else 'off'} (/model audit)",
        f"Shell exfil guard: {'on' if config.SHELL_EXFIL_GUARD else 'off'}",
        f"Max agent steps per turn: {config.MAX_AGENT_ITERATIONS}",
        *model_tier_lines(),
        (
            "Llama structured tools: "
            + (
                f"level {config.LLAMA_STRUCTURED_TOOLS} "
                f"(repair max {config.LLAMA_STRUCTURED_RETRY_MAX_PER_TURN}/turn, "
                f"json→grammar {'on' if config.LLAMA_STRUCTURED_JSON_THEN_GRAMMAR else 'off'})"
                if config.LLAMA_SERVER_ENABLED
                else "n/a (not llama-server)"
            )
        ),
    ]
    return lines


def project_rules_line(workspace: Path) -> str:
    ws = workspace.resolve()
    for rel in RULE_CANDIDATES:
        if (ws / rel).is_file():
            return f"Project rules: loaded from {rel}"
    return "Project rules: none (add .local-agent/rules.md or AGENTS.md)"


def vision_line(model_id: str) -> str:
    from magent import config

    if config.VISION_LLAMA_ENABLED or config.VISION_MODEL_ID:
        host = config.VISION_LM_HOST or "(not set)"
        return (
            f"Vision bridge: {config.VISION_MODEL_ID or '?'} @ {host} "
            + ("(loads only for attached images)" if config.VISION_LLAMA_ENABLED else "(external)")
        )
    if model_supports_vision(model_id):
        return f"Vision (smoke QA): supported for model {model_id}"
    return (
        f"Vision: not configured for {model_id} — set MAGENT_VISION_LLAMA_MODEL for Qwen2.5-VL on :8081"
    )


def last_turn_lines(trust: TurnTrustReport | None) -> list[str]:
    if not trust:
        return ["Last completed turn: (none yet this session)"]
    return ["Last completed turn gates:"] + [f"  {ln}" for ln in trust.as_completion_lines()]


def last_turn_mode_lines(mode: TurnModeReport | None) -> list[str]:
    if not mode:
        return []
    return ["Last turn mode (from latest prompt):"] + [
        f"  {ln}" for ln in mode.status_lines()
    ]