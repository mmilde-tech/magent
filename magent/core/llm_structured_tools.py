# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""llama-server json_schema / GBNF completions when native tool_calls are weak."""

from __future__ import annotations

import json
import time
from typing import Any

from openai import OpenAI
from openai.types.chat import ChatCompletionMessage

from magent import config
from magent.core.llm_chat import CancelCheck, LiveHook
from magent.core.llm_limits import effective_llm_max_tokens, effective_structured_repair_max_tokens
from magent.core.tool_call_heal import heal_message_tool_calls, still_needs_structured_retry
from magent.core.llm_retry import call_with_llm_retries
from magent.core.llm_stream_stats import StreamProgress, chars_to_token_estimate
from magent.core.context_manager import estimate_message_chars
from magent.core.model_profiles import profile_temperature
from magent.core.structured_tool_policy import (
    HardenOutcome,
    StructuredToolTurnState,
    apply_content_parse_only,
    describe_tool_problem,
    grammar_preferred,
    json_schema_preferred,
    retry_failure_nudge,
    should_run_structured_retry,
)
from magent.core.tool_call_parse import (
    _allowed_names,
    _to_openai_tool_calls,
    extract_tool_calls_from_text,
    parse_tool_payload,
)
from magent.core.tool_grammar import grammar_available, load_tool_grammar

_STRUCTURED_HINT = (
    "[mAgent] Respond with a JSON array only — no prose. "
    'Each item: {"name": "<tool_name>", "arguments": {<args object>}}. '
    "Required fields must be non-empty strings (path, command, query, patch, old_string, message)."
)


def build_tool_calls_json_schema(tool_schemas: list[dict[str, Any]]) -> dict[str, Any]:
    names = sorted(_allowed_names(tool_schemas))
    if not names:
        names = ["read_file"]
    return {
        "type": "array",
        "minItems": 1,
        "maxItems": 8,
        "items": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "enum": names},
                "arguments": {"type": "object"},
            },
            "required": ["name", "arguments"],
            "additionalProperties": False,
        },
    }


def _entries_from_raw(raw: str, allowed: set[str]) -> tuple[list[dict[str, Any]], str | None]:
    entries = extract_tool_calls_from_text(raw, allowed_names=allowed)
    if entries:
        return entries, None
    try:
        data = json.loads(raw)
        entries = parse_tool_payload(data, allowed)
        if entries:
            return entries, None
        return [], "Structured output parsed but no allowed tool names matched."
    except json.JSONDecodeError as e:
        return [], f"Structured output was not valid JSON: {e}"


def _completion_base(
    client: OpenAI,
    *,
    model: str,
    messages: list[dict[str, Any]],
    tool_schemas: list[dict[str, Any]],
) -> tuple[dict[str, Any], StreamProgress]:
    prompt_est = chars_to_token_estimate(estimate_message_chars(messages))
    progress = StreamProgress(prompt_est=prompt_est)
    msgs = list(messages)
    msgs.append({"role": "user", "content": _STRUCTURED_HINT})
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": msgs,
        "temperature": config.LLM_TEMPERATURE,
        "max_tokens": effective_structured_repair_max_tokens(model),
        "stream": False,
    }
    temp_override = profile_temperature(model)
    if temp_override is not None:
        kwargs["temperature"] = temp_override
    return kwargs, progress


def _run_one_completion(
    client: OpenAI,
    kwargs: dict[str, Any],
    progress: StreamProgress,
    allowed: set[str],
) -> tuple[ChatCompletionMessage | None, str | None, str | None]:
    """Returns (message, error, parse_error)."""
    started = time.monotonic()

    def _create():
        return client.chat.completions.create(**kwargs)

    try:
        response = call_with_llm_retries(_create)
    except Exception as e:
        return None, str(e), None

    progress.elapsed_sec = time.monotonic() - started
    msg = response.choices[0].message
    raw = (msg.content or "").strip()
    progress.output_chars = len(raw)
    entries, parse_err = _entries_from_raw(raw, allowed)
    if not entries:
        return None, parse_err or "No tool calls in structured output", None
    tool_calls = _to_openai_tool_calls(entries)
    out = ChatCompletionMessage(role="assistant", content=None, tool_calls=tool_calls)
    return out, None, None


def complete_structured_tool_calls(
    client: OpenAI,
    *,
    model: str,
    messages: list[dict[str, Any]],
    tool_schemas: list[dict[str, Any]],
    stream: bool,
    on_live: LiveHook = None,
    should_cancel: CancelCheck = None,
) -> tuple[ChatCompletionMessage | None, str | None, StreamProgress, str | None]:
    """json_schema → GBNF fallback when enabled. Returns (msg, err, progress, method)."""
    del stream
    kwargs, progress = _completion_base(
        client, model=model, messages=messages, tool_schemas=tool_schemas
    )
    if should_cancel and should_cancel():
        return None, "Cancelled", progress, None

    allowed = _allowed_names(tool_schemas)
    schema = build_tool_calls_json_schema(tool_schemas)
    grammar = load_tool_grammar() if grammar_available() else None
    errors: list[str] = []

    def _notify(method: str, names: str) -> None:
        if on_live:
            on_live(f"Structured tools ({method}): {names}", progress)

    if json_schema_preferred():
        kw = dict(kwargs)
        kw["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "magent_tool_batch",
                "strict": True,
                "schema": schema,
            },
        }
        msg, err, _ = _run_one_completion(client, kw, progress, allowed)
        if msg and msg.tool_calls:
            names = ", ".join(tc.function.name for tc in msg.tool_calls)
            _notify("json_schema", names)
            return msg, None, progress, "json_schema"
        if err:
            errors.append(f"json_schema: {err}")

    try_grammar = grammar and (
        grammar_preferred()
        or config.LLAMA_STRUCTURED_JSON_THEN_GRAMMAR
        or errors
    )
    if try_grammar and grammar:
        kw = dict(kwargs)
        kw.pop("response_format", None)
        extra = dict(kw.get("extra_body") or {})
        extra["grammar"] = grammar
        kw["extra_body"] = extra
        msg, err, _ = _run_one_completion(client, kw, progress, allowed)
        if msg and msg.tool_calls:
            names = ", ".join(tc.function.name for tc in msg.tool_calls)
            _notify("gbnf", names)
            return msg, None, progress, "gbnf"
        if err:
            errors.append(f"gbnf: {err}")

    combined = "; ".join(errors) if errors else "structured tool completion failed"
    return None, combined, progress, None


def apply_llama_tool_hardening(
    message: ChatCompletionMessage | None,
    tool_schemas: list[dict[str, Any]] | None,
    *,
    client: OpenAI | None = None,
    model: str = "",
    messages: list[dict[str, Any]] | None = None,
    stream: bool = False,
    on_live: LiveHook = None,
    should_cancel: CancelCheck = None,
    state: StructuredToolTurnState | None = None,
) -> tuple[ChatCompletionMessage | None, HardenOutcome, str | None, StreamProgress | None]:
    """
    Returns (message, outcome, guidance_nudge_or_none, extra_progress).
  guidance_nudge is set when retry failed so the turn can push_guidance once.
    """
    if message is None or not tool_schemas:
        return message, "unchanged", None, None
    if client is not None:
        from magent.core.capabilities import provider_has_native_tools
        from magent.providers import provider_of

        if provider_has_native_tools(provider_of(client)):
            return message, "unchanged", None, None

    state = state or StructuredToolTurnState()
    message, parse_outcome = apply_content_parse_only(message, tool_schemas)
    if parse_outcome == "parsed_content":
        return message, "parsed_content", None, None

    if getattr(message, "tool_calls", None):
        message, healed, _heal_notes = heal_message_tool_calls(message, tool_schemas)
        if healed and not still_needs_structured_retry(message):
            return message, "healed_inline", None, None

    if not should_run_structured_retry(message, tool_schemas, state):
        from magent.core.tool_call_parse import tool_calls_need_structured_retry

        if (
            tool_schemas
            and config.LLAMA_STRUCTURED_TOOLS >= 2
            and not state.can_retry()
            and tool_calls_need_structured_retry(message, tool_schemas)
        ):
            problem = describe_tool_problem(message)
            nudge = retry_failure_nudge(
                problem=problem,
                error=state.last_error,
                retries_left=0,
            )
            return message, "retry_exhausted", nudge, None
        return message, "unchanged", None, None

    if client is None or messages is None:
        return message, "retry_skipped", None, None

    state.retries_used += 1
    retry_msg, err, progress, method = complete_structured_tool_calls(
        client,
        model=model,
        messages=messages,
        tool_schemas=tool_schemas,
        stream=stream,
        on_live=on_live,
        should_cancel=should_cancel,
    )
    state.last_error = err
    state.last_method = method

    if retry_msg and retry_msg.tool_calls:
        return retry_msg, "structured_retry", None, progress

    problem = describe_tool_problem(message)
    retries_left = max(0, config.LLAMA_STRUCTURED_RETRY_MAX_PER_TURN - state.retries_used)
    nudge = retry_failure_nudge(problem=problem, error=err, retries_left=retries_left)
    return message, "retry_exhausted", nudge, progress