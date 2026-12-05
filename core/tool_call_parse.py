# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Recover tool calls from assistant text when the API omits tool_calls (llama/Qwen)."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from openai.types.chat import ChatCompletionMessage
from openai.types.chat.chat_completion_message_tool_call import (
    ChatCompletionMessageToolCall,
    Function,
)

_HERMES_BLOCK = re.compile(
    r"<tool_call>\s*(\{.*?\})\s*</tool_call>",
    re.DOTALL | re.IGNORECASE,
)
_JSON_FENCE = re.compile(r"```(?:json)?\s*(\[[\s\S]*?\]|{[\s\S]*?})\s*```", re.IGNORECASE)
_ARRAY_START = re.compile(r"\[\s*\{", re.MULTILINE)


def _allowed_names(tool_schemas: list[dict[str, Any]] | None) -> set[str]:
    if not tool_schemas:
        return set()
    out: set[str] = set()
    for t in tool_schemas:
        fn = t.get("function") if isinstance(t, dict) else None
        if isinstance(fn, dict) and fn.get("name"):
            out.add(str(fn["name"]))
    return out


def _normalize_entry(raw: dict[str, Any], allowed: set[str]) -> dict[str, Any] | None:
    name = raw.get("name") or raw.get("tool")
    if not name or (allowed and str(name) not in allowed):
        return None
    args = raw.get("arguments") or raw.get("args") or raw.get("parameters")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return None
    return {"name": str(name), "arguments": args}


def parse_tool_payload(data: Any, allowed: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                norm = _normalize_entry(item, allowed)
                if norm:
                    out.append(norm)
    elif isinstance(data, dict):
        if "tool_calls" in data and isinstance(data["tool_calls"], list):
            return parse_tool_payload(data["tool_calls"], allowed)
        norm = _normalize_entry(data, allowed)
        if norm:
            out.append(norm)
    return out


def extract_tool_calls_from_text(
    text: str,
    *,
    allowed_names: set[str] | None = None,
) -> list[dict[str, Any]]:
    if not text or not text.strip():
        return []
    allowed = allowed_names or set()
    chunks: list[str] = []
    for m in _HERMES_BLOCK.finditer(text):
        chunks.append(m.group(1))
    for m in _JSON_FENCE.finditer(text):
        chunks.append(m.group(1))
    if not chunks and _ARRAY_START.search(text):
        start = text.find("[")
        end = text.rfind("]")
        if start != -1 and end > start:
            chunks.append(text[start : end + 1])
    calls: list[dict[str, Any]] = []
    seen: set[str] = set()
    for chunk in chunks:
        try:
            data = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        for ent in parse_tool_payload(data, allowed):
            sig = json.dumps(ent, sort_keys=True, ensure_ascii=False)
            if sig in seen:
                continue
            seen.add(sig)
            calls.append(ent)
        if calls:
            break
    return calls[:8]


def _to_openai_tool_calls(entries: list[dict[str, Any]]) -> list[ChatCompletionMessageToolCall]:
    out: list[ChatCompletionMessageToolCall] = []
    for ent in entries:
        out.append(
            ChatCompletionMessageToolCall(
                id=f"call_{uuid.uuid4().hex[:12]}",
                type="function",
                function=Function(
                    name=ent["name"],
                    arguments=json.dumps(ent["arguments"], ensure_ascii=False),
                ),
            )
        )
    return out


def enrich_message_tool_calls(
    message: ChatCompletionMessage,
    tool_schemas: list[dict[str, Any]] | None,
) -> ChatCompletionMessage:
    """Attach tool_calls parsed from content when the API returned none."""
    if message.tool_calls:
        return message
    allowed = _allowed_names(tool_schemas)
    entries = extract_tool_calls_from_text(message.content or "", allowed_names=allowed)
    if not entries:
        return message
    tool_calls = _to_openai_tool_calls(entries)
    return ChatCompletionMessage(
        role=message.role,
        content=message.content,
        tool_calls=tool_calls,
    )


def tool_calls_need_structured_retry(
    message: ChatCompletionMessage,
    tool_schemas: list[dict[str, Any]] | None,
) -> bool:
    from core.tool_call_heal import still_needs_structured_retry

    allowed = _allowed_names(tool_schemas)
    if message.tool_calls:
        for tc in message.tool_calls:
            name = (tc.function.name or "").strip()
            if not name or (allowed and name not in allowed):
                return True
        return still_needs_structured_retry(message)
    text = message.content or ""
    if extract_tool_calls_from_text(text, allowed_names=allowed):
        return False  # enrich path handles
    return False