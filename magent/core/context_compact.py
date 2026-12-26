# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""LLM summarization of old chat turns before mechanical context drop."""

from __future__ import annotations

import time
from typing import Any, Callable

from magent import config
from magent.core.context_manager import (
    _drop_head_unit,
    _latest_user_turn,
    estimate_message_chars,
    repair_orphan_tool_calls,
)
from magent.core.text_sanitize import strip_think_blocks
from magent.core.turn_guidance import CONTEXT_COMPACT_MARKER, is_context_compact_summary
from magent.core.turn_repair import sanitize_tool_history

COMPACT_MARKER = CONTEXT_COMPACT_MARKER

RecordUsageFn = Callable[[Any], None] | None
ActivityFn = Callable[[str], None] | None
WarnFn = Callable[[str], None] | None


def _message_to_transcript_lines(m: dict[str, Any]) -> list[str]:
    role = m.get("role")
    lines: list[str] = []
    if role == "user":
        c = m.get("content")
        if isinstance(c, str) and not is_context_compact_summary(c):
            lines.append(f"User: {c[:2500]}")
    elif role == "assistant":
        c = m.get("content") or ""
        if isinstance(c, str) and c.strip():
            lines.append(f"Assistant: {strip_think_blocks(c)[:2000]}")
        for tc in m.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            name = fn.get("name") or "tool"
            args = fn.get("arguments") or ""
            if isinstance(args, str) and len(args) > 400:
                args = args[:400] + "…"
            lines.append(f"Assistant called {name}({args})")
    elif role == "tool":
        c = m.get("content")
        if isinstance(c, str):
            if len(c) > 900:
                c = c[:900] + "…[truncated]"
            lines.append(f"Tool result: {c}")
    return lines


def _transcript_from_messages(chunk: list[dict[str, Any]], *, max_chars: int) -> str:
    lines: list[str] = []
    total = 0
    for m in chunk:
        for line in _message_to_transcript_lines(m):
            if total + len(line) + 1 > max_chars:
                lines.append("…[transcript truncated for summarization]")
                return "\n".join(lines)
            lines.append(line)
            total += len(line) + 1
    return "\n".join(lines)


def _count_assistant_units(rest: list[dict[str, Any]]) -> int:
    n = 0
    i = 0
    while i < len(rest):
        if rest[i].get("role") == "assistant":
            n += 1
            i += 1
            while i < len(rest) and rest[i].get("role") == "tool":
                i += 1
            continue
        i += 1
    return n


def _tail_start_index(rest: list[dict[str, Any]], keep_recent: int) -> int:
    """Index into rest: everything from here to end is kept verbatim."""
    if keep_recent <= 0 or not rest:
        return len(rest)
    i = len(rest)
    units = 0
    while i > 0 and units < keep_recent:
        if rest[i - 1].get("role") == "tool":
            i -= 1
            continue
        if rest[i - 1].get("role") == "assistant":
            units += 1
            i -= 1
            while i > 0 and rest[i - 1].get("role") == "tool":
                i -= 1
            continue
        i -= 1
    return max(0, i)


def _count_drops_until_fit(
    head: list[dict[str, Any]], rest: list[dict[str, Any]], target: int
) -> int:
    drops = 0
    work = list(rest)
    while work and estimate_message_chars(head + work) > target:
        work = _drop_head_unit(work)
        drops += 1
    return drops


def partition_for_compact(
    messages: list[dict[str, Any]],
    *,
    target_chars: int,
    keep_recent_units: int,
    min_units_to_summarize: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]] | None]:
    """
    Return (head_prefix, chunk_to_summarize, tail_keep).
    head_prefix is system + optional pinned user (no compact block yet).
    Returns chunk_to_summarize None if compaction should not run.
    """
    if not messages:
        return [], [], None
    system = messages[0] if messages[0].get("role") == "system" else None
    body = messages[1:] if system else list(messages)
    existing_compact: dict[str, Any] | None = None
    filtered: list[dict[str, Any]] = []
    for m in body:
        c = m.get("content")
        if (
            m.get("role") == "user"
            and isinstance(c, str)
            and is_context_compact_summary(c)
        ):
            existing_compact = m
            continue
        filtered.append(m)

    pinned = _latest_user_turn(filtered)
    rest = [m for m in filtered if m is not pinned]
    head: list[dict[str, Any]] = []
    if system:
        head.append(system)

    drops = _count_drops_until_fit(head + ([pinned] if pinned else []), rest, target_chars)
    if drops < min_units_to_summarize:
        return head, [], None

    tail_at = _tail_start_index(rest, keep_recent_units)
    to_summarize = rest[:tail_at]
    tail = rest[tail_at:]
    if not to_summarize or _count_assistant_units(to_summarize) < min_units_to_summarize:
        return head, [], None
    if existing_compact is not None:
        to_summarize = [existing_compact, *to_summarize]
    if pinned is not None:
        head.append(pinned)
    return head, to_summarize, tail


def _build_compact_prompt(transcript: str, previous_summary: str | None) -> list[dict[str, Any]]:
    prev = ""
    if previous_summary:
        prev = f"Previous session summary (merge and update, do not drop still-relevant paths):\n{previous_summary}\n\n"
    user = (
        f"{COMPACT_MARKER}\n"
        "Summarize the following earlier agent conversation so the coding agent can continue.\n"
        "Include only facts from the transcript:\n"
        "- User goals, constraints, and file paths mentioned\n"
        "- Files modified, created, or read (exact paths)\n"
        "- Bugs found/fixed, verification (syntax/smoke/runtime) outcomes\n"
        "- Open issues or next steps\n"
        "Use concise bullets. Do not invent paths or results.\n\n"
        f"{prev}"
        f"Transcript:\n{transcript}"
    )
    return [
        {
            "role": "system",
            "content": "You compress chat history for a local coding agent. Output only the summary bullets.",
        },
        {"role": "user", "content": user},
    ]


def _previous_summary_text(messages: list[dict[str, Any]]) -> str | None:
    for m in messages:
        c = m.get("content")
        if (
            m.get("role") == "user"
            and isinstance(c, str)
            and is_context_compact_summary(c)
        ):
            return c[len(COMPACT_MARKER) :].strip()
    return None


def try_llm_compact_context(
    client: Any,
    model_id: str,
    messages: list[dict[str, Any]],
    target_chars: int,
    *,
    last_compact_at: float = 0.0,
    force: bool = False,
    on_compact_done: Callable[[], None] | None = None,
    on_activity: ActivityFn = None,
    on_warn: WarnFn = None,
    record_usage: RecordUsageFn = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Summarize droppable prefix; returns (messages, True) when history was rewritten."""
    if not config.LLM_CONTEXT_COMPACT_ENABLED:
        return messages, False
    if not client or not model_id:
        return messages, False
    if (
        not force
        and last_compact_at
        and (time.monotonic() - last_compact_at) < config.LLM_CONTEXT_COMPACT_COOLDOWN_SEC
    ):
        return messages, False

    head, to_summarize, tail = partition_for_compact(
        messages,
        target_chars=target_chars,
        keep_recent_units=config.LLM_CONTEXT_COMPACT_KEEP_RECENT,
        min_units_to_summarize=config.LLM_CONTEXT_COMPACT_MIN_UNITS,
    )
    if not to_summarize or tail is None:
        return messages, False

    prev = _previous_summary_text(messages)
    transcript = _transcript_from_messages(
        to_summarize, max_chars=config.LLM_CONTEXT_COMPACT_INPUT_MAX_CHARS
    )
    if not transcript.strip():
        return messages, False

    if on_activity:
        on_activity("Context near limit — summarizing earlier turns…")
    from magent.core.llm_chat import complete_chat

    prompt = _build_compact_prompt(transcript, prev)
    try:
        from magent.providers.roles import role_client

        client, model_id = role_client("compact", client, model_id)
    except Exception:
        pass  # role misconfigured: summarize with the main model
    message, err, progress = complete_chat(
        client,
        model=model_id,
        messages=prompt,
        tools=None,
        stream=False,
    )
    if record_usage and progress:
        record_usage(progress)
    if err or message is None:
        if on_warn:
            on_warn(f"Context compaction skipped ({(err or 'no response')[:80]}).")
        return messages, False

    raw = (message.content or "").strip()
    summary = strip_think_blocks(raw).strip()
    if not summary:
        return messages, False
    summary = summary[: config.LLM_CONTEXT_COMPACT_OUTPUT_MAX_CHARS]

    compact_msg = {
        "role": "user",
        "content": f"{COMPACT_MARKER}\n{summary}",
    }
    system = head[0] if head and head[0].get("role") == "system" else None
    pinned = None
    rest_head = head[1:] if system else head
    if rest_head and rest_head[-1].get("role") == "user":
        pinned = rest_head[-1]

    new_head: list[dict[str, Any]] = []
    if system:
        new_head.append(system)
    new_head.append(compact_msg)
    if pinned is not None:
        new_head.append(pinned)

    merged = repair_orphan_tool_calls(sanitize_tool_history(new_head + tail))
    if on_compact_done:
        on_compact_done()
    if on_warn:
        est = estimate_message_chars(merged) // 4
        on_warn(
            f"Context compacted — earlier turns summarized (~{est}k tok est.). "
            "Recent steps kept verbatim."
        )
    return merged, True