# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Per-step thinking for hybrid models: reason where it pays, act fast elsewhere.

Thinking on: the first step of a turn (planning), and any step that follows a failed
tool call or an mAgent gate nudge (recovery). Thinking off: routine steps after tool
calls that succeeded (reads, listings, edits that applied).
"""

from __future__ import annotations

import json
from typing import Any

from core.model_profiles import adaptive_thinking_profile


def _tool_result_failed(content: Any) -> bool:
    if not isinstance(content, str):
        return False
    try:
        data = json.loads(content)
    except (ValueError, TypeError):
        return False
    return isinstance(data, dict) and data.get("success") is False


def needs_thinking(messages: list[dict[str, Any]]) -> bool:
    """True when the messages since the model's last reply call for reasoning."""
    for msg in reversed(messages):
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        if role == "assistant":
            return False
        if role == "tool" and _tool_result_failed(msg.get("content")):
            return True
        if role == "user":
            # A gate nudge or a new user message: plan before acting.
            return True
    # No reply yet this conversation: first step.
    return True


def step_thinking(
    model_id: str | None,
    messages: list[dict[str, Any]],
    *,
    iteration: int,
) -> bool | None:
    """Thinking for this step: True/False for adaptive models, None to leave the default."""
    if adaptive_thinking_profile(model_id) is None:
        return None
    if iteration <= 1:
        return True
    return needs_thinking(messages)
