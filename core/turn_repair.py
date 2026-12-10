# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import json
from typing import Any

from config import CONTEXT_ABORTED_TOOL_ARG_MAX_CHARS, TOOL_READ_FILE_MAX_CHARS

_INVALID_ARGS_MARK = "_invalid_arguments"


def is_invalid_repair_placeholder(parsed: Any) -> bool:
    return isinstance(parsed, dict) and parsed.get(_INVALID_ARGS_MARK) is True


def tool_arguments_json_is_repair_placeholder(args: str) -> bool:
    raw = (args or "").strip()
    if _INVALID_ARGS_MARK not in raw:
        return False
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return False
    return is_invalid_repair_placeholder(parsed)


def malformed_tool_arguments_message() -> str:
    return (
        "Tool arguments were invalid JSON (often max_tokens cut off mid-string on local models). "
        "Use smaller edit_file hunks, apply_patch, or replace_block — not whole-file payloads."
    )


def parse_tool_arguments(args: str) -> tuple[dict[str, Any], str | None]:
    """Parse tool call JSON; non-object payloads return an error string."""
    raw = (args or "").strip() or "{}"
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}, "Malformed tool arguments (expected a JSON object)."
    if not isinstance(parsed, dict):
        return {}, "Tool arguments must be a JSON object."
    if is_invalid_repair_placeholder(parsed):
        return {}, malformed_tool_arguments_message()
    return parsed, None


_CANCELLED_TOOL = json.dumps(
    {"success": False, "error": "Cancelled or interrupted before this tool finished."},
    ensure_ascii=False,
)


def repair_orphan_tool_calls(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Insert tool results for assistant tool_calls that never got a reply (LM Studio requires pairs)."""
    if not messages:
        return messages
    out: list[dict[str, Any]] = []
    i = 0
    while i < len(messages):
        m = messages[i]
        if m.get("role") == "assistant" and m.get("tool_calls"):
            out.append(m)
            needed = {
                tc.get("id")
                for tc in m["tool_calls"]
                if isinstance(tc, dict) and tc.get("id")
            }
            j = i + 1
            tool_msgs: list[dict[str, Any]] = []
            while j < len(messages) and messages[j].get("role") == "tool":
                tool_msgs.append(messages[j])
                j += 1
            answered = {
                t.get("tool_call_id")
                for t in tool_msgs
                if isinstance(t.get("tool_call_id"), str)
            }
            legacy_untagged = (
                tool_msgs
                and not answered
                and all(not t.get("tool_call_id") for t in tool_msgs)
            )
            if legacy_untagged and len(tool_msgs) >= len(needed):
                out.extend(tool_msgs[: len(needed)])
            else:
                for tid in sorted(needed - answered):
                    out.append(
                        {"role": "tool", "tool_call_id": tid, "content": _CANCELLED_TOOL}
                    )
                out.extend(tool_msgs)
            i = j
            continue
        out.append(m)
        i += 1
    return out


def cap_read_file_result(result: dict[str, Any]) -> dict[str, Any]:
    """Keep read_file tool JSON small so the next LM Studio request is not overloaded."""
    if not result.get("success"):
        return result
    content = result.get("content")
    if not isinstance(content, str) or len(content) <= TOOL_READ_FILE_MAX_CHARS:
        return result
    total = result.get("total_lines")
    path = result.get("path", "")
    head = content[: TOOL_READ_FILE_MAX_CHARS // 2]
    tail = content[-(TOOL_READ_FILE_MAX_CHARS // 4) :]
    trimmed = (
        f"{head}\n…[{len(content) - len(head) - len(tail)} chars omitted]…\n{tail}"
    )
    out = dict(result)
    out["content"] = trimmed
    out["truncated_for_context"] = True
    out["hint"] = (
        f"Full file is {len(content)} chars. Call read_file on {path!r} with "
        "start_line/end_line for the section you need."
    )
    if isinstance(total, int):
        out["total_lines"] = total
    return out


def cap_tool_result(name: str, result: dict[str, Any]) -> dict[str, Any]:
    if name == "read_file":
        return cap_read_file_result(result)
    if name in ("write_file", "edit_file") and isinstance(result, dict):
        out = dict(result)
        out.pop("backup", None)
        out.pop("backup_file", None)
        return out
    return result


_DROPPED_STREAM_NOTE = json.dumps(
    {
        "_dropped": "aborted_or_failed_tool_stream",
        "note": "Original tool arguments were removed from session history to save context.",
    },
    ensure_ascii=False,
)


def _tool_result_indicates_abort(content: str) -> bool:
    if not content:
        return True
    low = content.lower()
    markers = (
        "cancelled",
        "interrupted",
        "invalid tool arguments",
        _INVALID_ARGS_MARK,
        '"success": false',
        '"success":false',
    )
    return any(m in low for m in markers)


def sanitize_tool_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop invalid or aborted mega tool-call argument blobs from session history."""
    if not messages or CONTEXT_ABORTED_TOOL_ARG_MAX_CHARS <= 0:
        return messages

    from core.context_manager import CONTEXT_TOOL_CALL_ARG_MAX_CHARS, repair_tool_arguments

    results_by_id: dict[str, str] = {}
    for m in messages:
        if m.get("role") == "tool":
            tid = m.get("tool_call_id")
            if isinstance(tid, str):
                body = m.get("content")
                results_by_id[tid] = body if isinstance(body, str) else ""

    last_idx = len(messages) - 1
    out: list[dict[str, Any]] = []
    for i, m in enumerate(messages):
        if m.get("role") != "assistant" or not m.get("tool_calls"):
            out.append(m)
            continue
        new_tcs: list[Any] = []
        msg_changed = False
        for tc in m.get("tool_calls") or []:
            if not isinstance(tc, dict):
                new_tcs.append(tc)
                continue
            tid = tc.get("id") if isinstance(tc.get("id"), str) else ""
            fn = dict(tc.get("function") or {})
            args = fn.get("arguments") if isinstance(fn.get("arguments"), str) else ""
            if not args:
                new_tcs.append(tc)
                continue
            result_body = results_by_id.get(tid, "")
            orphan_tail = i == last_idx and tid and tid not in results_by_id
            shrink = False
            if _INVALID_ARGS_MARK in args:
                shrink = True
            elif len(args) > CONTEXT_ABORTED_TOOL_ARG_MAX_CHARS and (
                orphan_tail or _tool_result_indicates_abort(result_body)
            ):
                shrink = True
            if not shrink:
                new_tcs.append(tc)
                continue
            fn["arguments"] = (
                _DROPPED_STREAM_NOTE
                if len(args) > CONTEXT_ABORTED_TOOL_ARG_MAX_CHARS
                else repair_tool_arguments(args, max_chars=CONTEXT_TOOL_CALL_ARG_MAX_CHARS)
            )
            new_tcs.append({**tc, "function": fn})
            msg_changed = True
        out.append({**m, "tool_calls": new_tcs} if msg_changed else m)
    return out