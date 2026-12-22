# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""When/how to run structured tool repair (budget, fallbacks, user-visible limits)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from magent import config
from magent.core.tool_call_parse import enrich_message_tool_calls, tool_calls_need_structured_retry
from openai.types.chat import ChatCompletionMessage

HardenOutcome = Literal[
    "unchanged",
    "parsed_content",
    "healed_inline",
    "structured_retry",
    "retry_exhausted",
    "retry_skipped",
]


@dataclass
class StructuredToolTurnState:
    """Per-turn budget so structured repair cannot loop (extra latency cap)."""

    retries_used: int = 0
    last_error: str | None = None
    last_method: str | None = None

    def can_retry(self) -> bool:
        return self.retries_used < config.LLAMA_STRUCTURED_RETRY_MAX_PER_TURN


def describe_tool_problem(message: ChatCompletionMessage) -> str:
    if not message.tool_calls:
        return "no tool_calls in API response"
    parts: list[str] = []
    from magent.core.tool_args_required import missing_required_tool_args
    from magent.core.turn_repair import parse_tool_arguments

    for tc in message.tool_calls:
        name = (tc.function.name or "").strip() or "?"
        args, err = parse_tool_arguments(tc.function.arguments or "{}")
        if err:
            parts.append(f"{name}: {err}")
        elif missing := missing_required_tool_args(name, args):
            parts.append(f"{name}: missing {', '.join(missing)}")
    return "; ".join(parts) if parts else "weak tool_calls"


def retry_failure_nudge(
    *,
    problem: str,
    error: str | None,
    retries_left: int,
) -> str:
    err_bit = f" Server: {(error or 'parse failed')[:180]}." if error else ""
    budget = (
        f"Structured repair budget: {retries_left} left this turn."
        if retries_left > 0
        else "Structured repair budget exhausted for this turn — fix in the next step."
    )
    return (
        "Native tool JSON was invalid. "
        f"({problem}).{err_bit} {budget} "
        "Call tools again with non-empty required fields (path, command, query, old_string, patch, …). "
        "Do not emit empty arguments objects."
    )


def apply_content_parse_only(
    message: ChatCompletionMessage,
    tool_schemas: list[dict[str, Any]] | None,
) -> tuple[ChatCompletionMessage, HardenOutcome]:
    if not tool_schemas or config.LLAMA_STRUCTURED_TOOLS < 1:
        return message, "unchanged"
    before = bool(message.tool_calls)
    message = enrich_message_tool_calls(message, tool_schemas)
    if message.tool_calls and not before:
        return message, "parsed_content"
    return message, "unchanged"


def should_run_structured_retry(
    message: ChatCompletionMessage,
    tool_schemas: list[dict[str, Any]] | None,
    state: StructuredToolTurnState,
) -> bool:
    if config.LLAMA_STRUCTURED_TOOLS < 2 or not config.LLAMA_SERVER_ENABLED:
        return False
    if not tool_schemas or not state.can_retry():
        return False
    return tool_calls_need_structured_retry(message, tool_schemas)


def grammar_preferred() -> bool:
    if config.LLAMA_TOOL_GRAMMAR:
        return True
    return config.LLAMA_STRUCTURED_TOOLS >= 3


def json_schema_preferred() -> bool:
    if grammar_preferred() and not config.LLAMA_STRUCTURED_JSON_THEN_GRAMMAR:
        return False
    return config.LLAMA_TOOL_JSON_SCHEMA