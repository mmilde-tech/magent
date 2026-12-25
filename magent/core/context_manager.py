# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
from typing import Any, Callable  # noqa: F401 — used by trim_context hooks

from magent.core.turn_guidance import is_context_compact_summary
from magent.core.turn_repair import repair_orphan_tool_calls, sanitize_tool_history

from magent import config
from magent.config import (
    CONTEXT_STALE_TOOL_MAX_CHARS,
    CONTEXT_TOOL_CALL_ARG_MAX_CHARS,
    CONTEXT_TOOL_RESULT_MAX_CHARS,
    CONTEXT_TRIM_TARGET_RATIO,
    CONTEXT_WARN_RATIO,
)
from magent.core.llm_limits import effective_context_char_limit
from magent.core.llm_stream_stats import format_token_count

WarnFn = Callable[[str], None] | None
CompactFn = Callable[[list[dict[str, Any]], int], tuple[list[dict[str, Any]], bool]] | None

# Rough chars reserved for tool JSON + chat template (on top of message bodies).
_CONTEXT_TOOLS_TEMPLATE_FUDGE_CHARS = 2048


def message_char_budget(
    model_id: str | None = None,
    *,
    max_chars: int | None = None,
    tool_schemas: list[dict[str, Any]] | None = None,
) -> int:
    """Char budget for chat messages only (tool schemas billed separately on the wire)."""
    limit = max_chars if max_chars is not None else effective_context_char_limit(model_id)
    if tool_schemas:
        from magent.core.tool_schema_compact import estimate_tool_schema_chars

        reserve = estimate_tool_schema_chars(tool_schemas) + _CONTEXT_TOOLS_TEMPLATE_FUDGE_CHARS
        limit = max(12_000, limit - reserve)
    return limit


def estimate_message_chars(messages: list[dict[str, Any]]) -> int:
    total = 0
    for m in messages:
        c = m.get("content")
        if isinstance(c, str):
            total += len(c)
        elif isinstance(c, list):
            total += len(json.dumps(c, ensure_ascii=False))
        if m.get("tool_calls"):
            total += len(json.dumps(m["tool_calls"], ensure_ascii=False))
    return total


_INVALID_TOOL_ARGUMENTS = json.dumps(
    {
        "_invalid_arguments": True,
        "note": "Tool arguments were not valid JSON and were dropped so the next model request cannot crash.",
    },
    ensure_ascii=False,
)


def _escape_controls_inside_strings(text: str) -> str:
    """Escape raw control characters that appear inside JSON strings.

    Newlines between tokens are legal JSON whitespace. A raw newline inside a
    string is not, and LM Studio turns that parse error into HTTP 500.
    """
    out: list[str] = []
    in_string = False
    escaped = False
    for ch in text:
        if not in_string:
            out.append(ch)
            if ch == '"':
                in_string = True
            continue
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "\\":
            out.append(ch)
            escaped = True
            continue
        if ch == '"':
            out.append(ch)
            in_string = False
            continue
        code = ord(ch)
        if code < 32:
            if ch == "\n":
                out.append("\\n")
            elif ch == "\r":
                out.append("\\r")
            elif ch == "\t":
                out.append("\\t")
            else:
                out.append(f"\\u{code:04x}")
            continue
        out.append(ch)
    return "".join(out)


def _parse_tool_json(text: str) -> Any | None:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        return json.loads(_escape_controls_inside_strings(text))
    except json.JSONDecodeError:
        return None


def _shrink_string_field(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    omitted = len(value) - limit
    keep = max(0, limit - 24)
    return f"{value[:keep]}…[{omitted} chars truncated]"


def _shrink_json_payload(parsed: Any, limit: int) -> str:
    """Serialize parsed JSON under limit without putting raw control characters in the text."""
    dumped = json.dumps(parsed, ensure_ascii=False)
    if len(dumped) <= limit:
        return dumped
    if isinstance(parsed, list):
        stub = json.dumps({"_truncated": True, "items": len(parsed)}, ensure_ascii=False)
        return stub if len(stub) <= limit else json.dumps({"_truncated": True})
    if not isinstance(parsed, dict):
        return _INVALID_TOOL_ARGUMENTS

    obj: dict[str, Any] = dict(parsed)
    budget = max(48, limit // max(1, len(obj)))

    for _ in range(16):
        long_keys = [k for k, v in obj.items() if isinstance(v, str) and len(v) > 80]
        if not long_keys:
            break
        key = max(long_keys, key=lambda k: len(obj[k]))
        obj[key] = _shrink_string_field(str(obj[key]), budget)
        dumped = json.dumps(obj, ensure_ascii=False)
        if len(dumped) <= limit:
            return dumped
        budget = max(48, budget // 2)

    keys = [k for k in obj.keys() if k != "_truncated"]
    stub: dict[str, Any] = {"_truncated": True, "keys": keys[:12]}
    for keep_key in ("path", "command", "name", "success"):
        val = obj.get(keep_key)
        if val is not None and (not isinstance(val, str) or len(val) <= 180):
            stub[keep_key] = val
    dumped = json.dumps(stub, ensure_ascii=False)
    if len(dumped) <= limit:
        return dumped
    return json.dumps({"_truncated": True}, ensure_ascii=False)


def _plain_truncate(text: str, limit: int) -> str:
    head = text[: limit // 2]
    tail = text[-(limit // 3) :]
    return f"{head}\n…[{len(text) - len(head) - len(tail)} chars truncated]…\n{tail}"


def repair_tool_arguments(arguments: str, *, max_chars: int | None = None) -> str:
    """Return tool-call arguments that LM Studio can JSON.parse.

    Valid JSON is left unchanged when it already fits. Raw control characters
    inside strings are escaped. Oversized objects shrink field-by-field and are
    serialized again, so a newline never lands inside a JSON string.
    """
    text = arguments if isinstance(arguments, str) else ""
    if not text.strip():
        return "{}"
    try:
        parsed = json.loads(text)
        valid = True
    except json.JSONDecodeError:
        parsed = _parse_tool_json(text)
        valid = False
    if parsed is None:
        from magent.tools.write_file_guard import peek_write_file_path

        path = peek_write_file_path(text)
        if path:
            return json.dumps({"path": path}, ensure_ascii=False)
        return _INVALID_TOOL_ARGUMENTS
    if valid and (max_chars is None or len(text) <= max_chars):
        return text
    if max_chars is None:
        return json.dumps(parsed, ensure_ascii=False)
    if not isinstance(parsed, (dict, list)):
        dumped = json.dumps(parsed, ensure_ascii=False)
        return dumped if len(dumped) <= max_chars else _INVALID_TOOL_ARGUMENTS
    return _shrink_json_payload(parsed, max_chars)


def _truncate_tool_content(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    parsed = _parse_tool_json(text)
    if isinstance(parsed, dict) and parsed.get("success") and isinstance(
        parsed.get("content"), str
    ):
        path = str(parsed.get("path") or "")
        if path and "total_lines" in parsed:
            stub = {
                "success": True,
                "_stale_read": True,
                "path": path,
                "total_lines": parsed.get("total_lines"),
                "note": (
                    "Earlier read_file output was removed from context. If you still need it, read "
                    "only that part again (symbol or start_line/end_line)."
                ),
            }
            return json.dumps(stub, ensure_ascii=False)
    if isinstance(parsed, (dict, list)):
        return _shrink_json_payload(parsed, limit)
    return _plain_truncate(text, limit)


def _rewrite_tool_calls(message: dict[str, Any], *, max_arg_chars: int | None) -> dict[str, Any]:
    tcs = message.get("tool_calls")
    if not tcs:
        return message
    new_tcs: list[Any] = []
    changed = False
    for tc in tcs:
        if not isinstance(tc, dict):
            new_tcs.append(tc)
            continue
        fn = dict(tc.get("function") or {})
        args = fn.get("arguments") or ""
        if not isinstance(args, str):
            new_tcs.append(tc)
            continue
        repaired = repair_tool_arguments(args, max_chars=max_arg_chars)
        if repaired != args:
            fn = {**fn, "arguments": repaired}
            new_tcs.append({**tc, "function": fn})
            changed = True
        else:
            new_tcs.append(tc)
    if not changed:
        return message
    return {**message, "tool_calls": new_tcs}


def _truncate_tool_call_args(message: dict[str, Any], max_arg_chars: int) -> dict[str, Any]:
    return _rewrite_tool_calls(message, max_arg_chars=max_arg_chars)


def _repair_message_tool_args(message: dict[str, Any]) -> dict[str, Any]:
    return _rewrite_tool_calls(message, max_arg_chars=None)


_STALE_SMOKE_STUB = json.dumps(
    {
        "success": True,
        "passed": False,
        "_stale": "Earlier run_web_smoke output removed from context.",
        "hint": "Call run_web_smoke for current failures.",
    },
    ensure_ascii=False,
)


def _collapse_stale_web_smoke_tools(
    messages: list[dict[str, Any]],
    *,
    keep_recent: int | None = None,
) -> list[dict[str, Any]]:
    """Keep the latest smoke tool result; stub older ones so scoped tasks don't loop on stale contrast."""
    keep = keep_recent if keep_recent is not None else config.CONTEXT_SMOKE_TOOL_KEEP
    if keep < 0:
        return messages
    smoke_ids: list[str] = []
    for m in messages:
        if m.get("role") != "assistant":
            continue
        for tc in m.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            if fn.get("name") == "run_web_smoke" and isinstance(tc.get("id"), str):
                smoke_ids.append(tc["id"])
    stale = set(smoke_ids[:-keep]) if len(smoke_ids) > keep else set()
    if not stale:
        return messages
    out: list[dict[str, Any]] = []
    for m in messages:
        if m.get("role") == "tool" and m.get("tool_call_id") in stale:
            out.append({**m, "content": _STALE_SMOKE_STUB})
            continue
        out.append(m)
    return out


def _shrink_stale_payloads(
    messages: list[dict[str, Any]],
    *,
    keep_recent: int = 2,
    preserve_tool_call_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Drop giant old_string/new_string dumps from earlier steps so small models stay focused."""
    tool_idxs = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
    asst_idxs = [
        i
        for i, m in enumerate(messages)
        if m.get("role") == "assistant" and m.get("tool_calls")
    ]
    stale_tools = set(tool_idxs[:-keep_recent]) if len(tool_idxs) > keep_recent else set()
    stale_asst = set(asst_idxs[:-keep_recent]) if len(asst_idxs) > keep_recent else set()
    if not stale_tools and not stale_asst:
        return messages
    out: list[dict[str, Any]] = []
    preserve = preserve_tool_call_ids or set()
    for i, m in enumerate(messages):
        if i in stale_tools:
            if m.get("tool_call_id") in preserve:
                out.append(m)
                continue
            c = m.get("content")
            if isinstance(c, str) and len(c) > CONTEXT_STALE_TOOL_MAX_CHARS:
                out.append({**m, "content": _truncate_tool_content(c, CONTEXT_STALE_TOOL_MAX_CHARS)})
                continue
        if i in stale_asst:
            out.append(_truncate_tool_call_args(m, CONTEXT_TOOL_CALL_ARG_MAX_CHARS))
            continue
        if m.get("role") == "assistant" and m.get("tool_calls"):
            out.append(_repair_message_tool_args(m))
            continue
        out.append(m)
    return out


def _shrink_tool_results(
    messages: list[dict[str, Any]],
    max_chars: int,
    *,
    preserve_tool_call_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Truncate large tool role payloads before dropping whole turns."""
    if estimate_message_chars(messages) <= max_chars:
        return messages
    out: list[dict[str, Any]] = []
    preserve = preserve_tool_call_ids or set()
    for m in messages:
        if m.get("role") != "tool":
            out.append(m)
            continue
        if m.get("tool_call_id") in preserve:
            out.append(m)
            continue
        c = m.get("content")
        if isinstance(c, str) and len(c) > CONTEXT_TOOL_RESULT_MAX_CHARS:
            from magent.core.context_pins import parse_tool_payload, re_read_stub

            parsed = parse_tool_payload(c)
            if parsed and parsed.get("path"):
                m = {**m, "content": re_read_stub(parsed)}
            else:
                m = {**m, "content": _truncate_tool_content(c, CONTEXT_TOOL_RESULT_MAX_CHARS)}
        out.append(m)
    return out


def _latest_user_turn(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pin the user's task message when trimming (skip gate nudges)."""
    from magent.core.turn_guidance import is_gate_nudge_content

    for m in reversed(messages):
        if m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, str) and (
            is_gate_nudge_content(c) or is_context_compact_summary(c)
        ):
            continue
        return m
    return None


def _drop_head_unit(rest: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop one logical unit from the front — assistant plus all following tool replies."""
    if not rest:
        return rest
    if rest[0].get("role") == "assistant":
        drop = 1
        i = 1
        while i < len(rest) and rest[i].get("role") == "tool":
            drop += 1
            i += 1
        return rest[drop:]
    return rest[1:]


def _drop_oldest(messages: list[dict[str, Any]], max_chars: int) -> list[dict[str, Any]]:
    if not messages:
        return messages
    system = messages[0] if messages[0].get("role") == "system" else None
    rest = messages[1:] if system else messages[:]
    pinned = _latest_user_turn(rest)
    if pinned is not None:
        rest = [m for m in rest if m is not pinned]
    head: list[dict[str, Any]] = []
    if system:
        head.append(system)
    if pinned is not None:
        head.append(pinned)
    while rest and estimate_message_chars(head + rest) > max_chars:
        rest = _drop_head_unit(rest)
    merged = head + rest
    return repair_orphan_tool_calls(sanitize_tool_history(merged))


def trim_context(
    messages: list[dict[str, Any]],
    *,
    model_id: str | None = None,
    max_chars: int | None = None,
    tool_schemas: list[dict[str, Any]] | None = None,
    force_shrink: bool = False,
    on_warn: WarnFn = None,
    compact: CompactFn = None,
    preserve_tool_call_ids: set[str] | None = None,
    on_read_unpinned: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """Shrink tool blobs, then drop oldest turns. Keeps system + recent tail.

    Tool-call arguments are always repaired to valid JSON first. A raw newline
    inside those strings makes LM Studio return HTTP 500.
    """
    limit = message_char_budget(model_id, max_chars=max_chars, tool_schemas=tool_schemas)
    messages = repair_orphan_tool_calls(messages)
    messages = sanitize_tool_history(messages)
    messages = _collapse_stale_web_smoke_tools(messages)
    messages = [_repair_message_tool_args(m) if m.get("tool_calls") else m for m in messages]
    before = estimate_message_chars(messages)
    over_budget = before > limit
    warn_fill = before >= int(limit * CONTEXT_WARN_RATIO)
    if not over_budget and not (force_shrink and warn_fill):
        if warn_fill and on_warn:
            est = format_token_count(before // 4)
            lim = format_token_count(limit // 4)
            on_warn(f"Context ~{est} tok (est.) — nearing limit ({lim}).")
        return messages

    # Rewriting earlier messages invalidates the server's prompt cache, so trim rarely:
    # leave the history untouched while it fits, then cut well below the limit in one pass.
    target = int(limit * CONTEXT_TRIM_TARGET_RATIO)
    if force_shrink:
        target = min(target, int(limit * 0.55))
    messages = _shrink_stale_payloads(
        messages, preserve_tool_call_ids=preserve_tool_call_ids
    )
    compressed = _shrink_tool_results(
        messages, target, preserve_tool_call_ids=preserve_tool_call_ids
    )
    if estimate_message_chars(compressed) < before:
        messages = compressed
        trimmed_tools = True
    else:
        trimmed_tools = False

    after_shrink = estimate_message_chars(messages)
    compacted = False
    dropped = False
    if after_shrink > target:
        if compact is not None:
            messages, compacted = compact(messages, target)
            after_shrink = estimate_message_chars(messages)
        if after_shrink > target:
            messages = _drop_oldest(messages, target)
            dropped = True

    final = estimate_message_chars(messages)
    if compacted:
        pass
    elif final >= int(limit * CONTEXT_WARN_RATIO) and on_warn:
        on_warn(
            f"Context trimmed (now ~{final // 4}k tok est.). "
            "Use /clear or shorter tasks if the model forgets earlier steps."
        )
    elif trimmed_tools and on_warn and dropped:
        on_warn("Compressed old tool output and dropped early messages to fit context.")

    if on_read_unpinned:
        from magent.core.context_pins import parse_tool_payload

        for m in messages:
            if m.get("role") != "tool":
                continue
            c = m.get("content")
            if not isinstance(c, str) or "re-read" not in c:
                continue
            parsed = parse_tool_payload(c)
            if parsed and parsed.get("stub"):
                p = parsed.get("path")
                if isinstance(p, str) and p.strip():
                    on_read_unpinned(p.strip())

    return messages


def audit_tool_call_json(messages: list[dict[str, Any]]) -> tuple[int, int]:
    """Return (assistant_tool_blocks, blocks_needing_repair)."""
    seen = 0
    repair = 0
    for m in messages:
        if m.get("role") != "assistant":
            continue
        for tc in m.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            args = fn.get("arguments") or ""
            if not isinstance(args, str) or not args.strip():
                continue
            seen += 1
            try:
                json.loads(args)
            except json.JSONDecodeError:
                repair += 1
                continue
            if repair_tool_arguments(args) != args:
                repair += 1
    return seen, repair


def doctor_context_lines(messages: list[dict[str, Any]]) -> list[str]:
    """Lines for /doctor — LM Studio tool-call argument safety."""
    seen, need = audit_tool_call_json(messages)
    if seen == 0:
        return ["Context tool-call JSON: OK (no tool history in session yet)."]
    if need == 0:
        return ["Context tool-call JSON: OK (OpenAI tool-args safe)."]
    return [
        f"Context tool-call JSON: {need}/{seen} tool block(s) need repair "
        "(auto-fixed on trim / before each model call)."
    ]