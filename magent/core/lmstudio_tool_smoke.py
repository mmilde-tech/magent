# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from magent.core import lmstudio
from magent.core.llm_chat import _looks_like_tool_schema_spam
from magent.config import (
    DOCTOR_TOOL_CALLING_TIMEOUT_SEC,
    LLAMA_SERVER_ENABLED,
    LM_STUDIO_HOST,
    MODEL_SERVER_NAME,
)

_LIST_DIR_TOOL = [
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "List files in a workspace directory.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    }
]


def doctor_tool_calling_lines(model_id: str) -> list[str]:
    """One-shot OpenAI-style tool probe for /doctor."""
    if not lmstudio.is_reachable():
        return [f"Tool API smoke: skip ({MODEL_SERVER_NAME} offline)."]
    body = {
        "model": model_id,
        "messages": [
            {
                "role": "user",
                "content": (
                    'Call list_directory with path "." only. '
                    "No other tools. No explanation in chat."
                ),
            }
        ],
        "tools": _LIST_DIR_TOOL,
        "tool_choice": "auto",
        "temperature": 0.1,
        "max_tokens": 256,
        "stream": False,
    }
    try:
        data = lmstudio._post(
            f"{LM_STUDIO_HOST}/v1/chat/completions",
            body,
            timeout=DOCTOR_TOOL_CALLING_TIMEOUT_SEC,
        )
    except Exception as exc:
        hint = (
            "Check llama-server finished loading (/serverlog) and nothing else is on :8080."
            if LLAMA_SERVER_ENABLED
            else "Check that the model is loaded and Local Server is running in LM Studio."
        )
        return [
            f"Tool API smoke: FAIL (HTTP {type(exc).__name__}: {str(exc)[:120]}).",
            hint,
        ]

    choices = data.get("choices") or []
    if not choices:
        return ["Tool API smoke: FAIL (empty completion)."]
    msg = choices[0].get("message") or {}
    content = (msg.get("content") or "").strip()
    tool_calls = msg.get("tool_calls") or []

    if tool_calls:
        fn = (tool_calls[0].get("function") or {}).get("name", "?")
        return [
            f"Tool API smoke: OK — tool_calls returned ({fn}).",
            "mAgent ACT mode can use edit_file / read_file with this load.",
        ]

    preview = content[:100].replace("\n", " ")
    if "im_start" in content or "`im_start`" in content or _looks_like_tool_schema_spam(content):
        return [
            "Tool API smoke: FAIL — template/JSON spam in chat (no tool_calls).",
            f"Preview: {preview or '(empty)'}",
            "Try Qwen2.5-Coder, lower context length (8k–16k), /model sync, reload GGUF.",
        ]
    if content:
        return [
            "Tool API smoke: FAIL — model replied in chat instead of tool_calls.",
            f"Preview: {preview}",
            "This load is unreliable for mAgent file tools.",
        ]
    return [
        "Tool API smoke: FAIL — empty reply with no tool_calls.",
        "Model may be overloaded or wrong chat template for tools.",
    ]