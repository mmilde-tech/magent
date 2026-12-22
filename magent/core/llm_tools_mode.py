# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Experimental tool-call strictness for LM Studio (off by default — easy to toggle)."""

from __future__ import annotations

import copy
from typing import Any

from magent import config


def prepare_chat_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    """
    When MAGENT_LLM_JSON_TOOLS=1, mark function tools strict (OpenAI-compatible).
    LM Studio support varies by model/build — treat as experimental.
    """
    if not tools or not config.LLM_JSON_TOOLS_EXPERIMENTAL:
        return tools
    out: list[dict[str, Any]] = []
    for tool in tools:
        t = copy.deepcopy(tool)
        if t.get("type") == "function":
            fn = t.get("function")
            if isinstance(fn, dict):
                fn["strict"] = True
        out.append(t)
    return out


def experimental_tool_choice() -> str | dict[str, Any] | None:
    """None = default 'auto'. Experimental mode keeps auto but strict schemas."""
    if not config.LLM_JSON_TOOLS_EXPERIMENTAL:
        return None
    return "auto"