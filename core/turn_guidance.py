# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from typing import Any

GUIDANCE_MARKER = "[mAgent guidance]"
CONTEXT_COMPACT_MARKER = "[mAgent context summary]"


def is_context_compact_summary(content: str) -> bool:
    return bool(content and content.startswith(CONTEXT_COMPACT_MARKER))


def is_gate_nudge_content(content: str) -> bool:
    """True for automatic gate/mAgent nudges (not the user's task message)."""
    if not content:
        return False
    if content.startswith(GUIDANCE_MARKER):
        return True
    return content.startswith(NUDGE_PREFIXES)


NUDGE_PREFIXES = (
    "Syntax verification blocked",
    "Built-in browser smoke",
    "Project verification blocked",
    "You described fixing files",
    "These files still fail syntax",
    "Your last assistant message was empty",
    "Continue the same task now",
    "Delivery gate:",
)


def push_guidance(
    messages: list[dict[str, Any]],
    content: str,
    *,
    trigger: str = "",
) -> None:
    """Append a gate nudge, replacing the previous nudge so retries do not stack."""
    try:
        from core.step_trace import on_guidance

        on_guidance(content, trigger=trigger or "push_guidance")
    except Exception:
        pass
    body = content if content.startswith(GUIDANCE_MARKER) else f"{GUIDANCE_MARKER}\n{content}"
    last = messages[-1] if messages else None
    if (
        isinstance(last, dict)
        and last.get("role") == "user"
        and isinstance(last.get("content"), str)
        and is_gate_nudge_content(last["content"])
    ):
        messages[-1] = {"role": "user", "content": body}
        return
    messages.append({"role": "user", "content": body})