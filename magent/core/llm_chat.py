# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

CancelCheck = Callable[[], bool] | None

from openai import OpenAI
from openai.types.chat import ChatCompletionMessage
from openai.types.chat.chat_completion_message_tool_call import (
    ChatCompletionMessageToolCall,
    Function,
)

from magent.config import (
    LLM_REPEAT_PENALTY,
    LLM_STREAM_INCLUDE_USAGE,
    LLM_TEMPERATURE,
    LLM_TOP_K,
    LLM_TOP_P,
    WRITE_FILE_STREAM_WARN_CHARS,
)
from magent.core.llm_limits import effective_llm_max_tokens
from magent.core.llm_retry import call_with_llm_retries, is_transient_llm_error
from magent.core.llm_tools_mode import experimental_tool_choice, prepare_chat_tools
from magent.core.model_profiles import adaptive_thinking_profile, profile_temperature
from magent.core.context_manager import estimate_message_chars
from magent.core.llm_stream_stats import (
    StreamProgress,
    apply_prompt_progress,
    apply_server_timings,
    apply_usage,
    chars_to_token_estimate,
    prompt_progress_hint,
)
from magent.core.text_sanitize import inside_think_block, strip_think_blocks

LiveHook = Callable[[str, StreamProgress], None] | None


def _llama_extras(client: Any) -> bool:
    """llama.cpp-only request fields (top_k, cache_prompt, chat_template_kwargs ...) — other servers reject them."""
    from magent.providers import provider_of

    return provider_of(client).llama_extras


def _looks_like_tool_schema_spam(text: str) -> bool:
    """Models weak on function-calling sometimes stream JSON schema noise as plain text."""
    if text.count('"') < 12:
        return False
    low = text.lower()
    hits = sum(1 for k in ('"description"', '"string"', '"type"', '"properties"') if k in low)
    return hits >= 2 and ('"description"' in low or '"properties"' in low)


def live_preview_text(buffer: str, *, max_chars: int | None = None) -> str:
    """Short status line from partial assistant output (activity bar, not full transcript)."""
    if max_chars is None:
        from magent import config

        if config.STREAM_VERBOSE:
            max_chars = config.STREAM_VERBOSE_LOG_MAX_CHARS
        else:
            max_chars = config.LIVE_PREVIEW_MAX_CHARS
    if not buffer:
        return ""
    if inside_think_block(buffer) and not strip_think_blocks(buffer).strip():
        return "Reasoning…"
    visible = strip_think_blocks(buffer).strip()
    if not visible:
        return "Composing response…"
    if _looks_like_tool_schema_spam(visible):
        return "Invalid tool output (model not using tool API — try Qwen Coder or Esc)"
    one_line = " ".join(visible.split())
    if len(one_line) > max_chars:
        return one_line[: max_chars - 1] + "…"
    return one_line


def _merge_tool_deltas(
    acc: dict[int, dict[str, Any]], tool_calls: list | None
) -> None:
    if not tool_calls:
        return
    for tc in tool_calls:
        idx = tc.index if tc.index is not None else 0
        slot = acc.setdefault(
            idx,
            {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
        )
        if tc.id:
            slot["id"] = tc.id
        if tc.function:
            if tc.function.name:
                slot["function"]["name"] = (
                    slot["function"]["name"] + tc.function.name
                )
            if tc.function.arguments:
                slot["function"]["arguments"] = (
                    slot["function"]["arguments"] + tc.function.arguments
                )


def _tool_names_from_acc(acc: dict[int, dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for idx in sorted(acc):
        name = (acc[idx].get("function") or {}).get("name") or ""
        if name:
            names.append(name)
    return names


def complete_chat(
    client: OpenAI,
    *,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict] | None,
    stream: bool,
    on_live: LiveHook = None,
    should_cancel: CancelCheck = None,
    temperature: float | None = None,
    workspace: Path | None = None,
    thinking: bool | None = None,
) -> tuple[ChatCompletionMessage | None, str | None, StreamProgress]:
    """
    Returns (message, error, progress). message matches non-streaming shape.
    on_live receives periodic preview strings during streaming.
    thinking=False asks the chat template to skip reasoning (Qwen `enable_thinking`).
    """
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": LLM_TEMPERATURE,
        "max_tokens": effective_llm_max_tokens(model),
    }
    tools = prepare_chat_tools(tools)
    if tools:
        kwargs["tools"] = tools
        choice = experimental_tool_choice()
        kwargs["tool_choice"] = choice if choice is not None else "auto"

    prompt_est = chars_to_token_estimate(estimate_message_chars(messages))
    progress = StreamProgress(prompt_est=prompt_est)

    if should_cancel and should_cancel():
        return None, "Cancelled", progress

    if temperature is not None:
        kwargs["temperature"] = temperature
    else:
        temp_override = profile_temperature(model)
        if temp_override is not None:
            kwargs["temperature"] = temp_override
    from magent.providers import provider_of
    from magent.security import internet

    provider = provider_of(client)
    if not provider.is_local and not internet.allows_cloud_models():
        # A cloud client created before the switch went off: never send the request.
        return None, (
            f"Internet is off (private mode): not sending this to cloud provider '{provider.name}'. "
            "Use /provider to pick a local one, or /internet ask."
        ), progress
    native_claude = provider.kind == "anthropic"
    if native_claude:
        # Adapter reads these (effort per step); never sent to the API as-is.
        kwargs["extra_body"] = {"magent_thinking": thinking}
    llama_extras = _llama_extras(client)
    if llama_extras:
        extra: dict[str, Any] = {}
        adaptive = adaptive_thinking_profile(model)
        top_p: float | None = None
        top_k: int | None = None
        if adaptive is not None:
            top_p, top_k = adaptive.top_p, adaptive.top_k
            if thinking is not False:
                # Thinking steps: no low edit-turn temperature (reasoning loops on it).
                if adaptive.thinking_temperature is not None:
                    kwargs["temperature"] = adaptive.thinking_temperature
                if adaptive.thinking_top_p is not None:
                    top_p = adaptive.thinking_top_p
        # Explicit env settings win over the profile.
        if LLM_TOP_P is not None:
            top_p = LLM_TOP_P
        if LLM_TOP_K is not None:
            top_k = LLM_TOP_K
        if top_p is not None:
            kwargs["top_p"] = top_p
        # Not OpenAI parameters: the SDK only passes them through extra_body.
        if top_k is not None:
            extra["top_k"] = top_k
        if LLM_REPEAT_PENALTY is not None:
            extra["repeat_penalty"] = LLM_REPEAT_PENALTY
        if thinking is not None:
            extra["chat_template_kwargs"] = {"enable_thinking": bool(thinking)}
        if extra:
            kwargs["extra_body"] = extra

    def _emit(hint: str) -> None:
        if on_live:
            on_live(hint, progress)

    def _create_once():
        return client.chat.completions.create(**kwargs)

    # The Anthropic SDK retries by itself; a second retry layer would multiply waits.
    retrying = (lambda fn: fn()) if native_claude else call_with_llm_retries

    if not stream:
        started = time.monotonic()
        try:
            response = retrying(_create_once)
        except Exception as e:
            return None, str(e), progress
        if should_cancel and should_cancel():
            return None, "Cancelled", progress
        progress.elapsed_sec = time.monotonic() - started
        apply_usage(progress, getattr(response, "usage", None))
        msg = response.choices[0].message
        progress.finish_reason = getattr(response.choices[0], "finish_reason", None)
        raw = msg.content or ""
        progress.output_chars = len(raw)
        if progress.completion_tokens is None:
            progress.completion_est = chars_to_token_estimate(len(raw))
        hint = live_preview_text(raw) or "Complete"
        _emit(hint)
        _record_usage(client, model, progress)
        return msg, None, progress

    kwargs["stream"] = True
    if LLM_STREAM_INCLUDE_USAGE:
        kwargs["stream_options"] = {"include_usage": True}
    if llama_extras:
        # cache_prompt: reuse the KV cache for the unchanged prompt prefix between steps.
        kwargs["extra_body"] = {
            **(kwargs.get("extra_body") or {}),
            "return_progress": True,
            "cache_prompt": True,
        }
    try:
        stream_resp = retrying(_create_once)
    except Exception as e:
        err = str(e)
        if LLM_STREAM_INCLUDE_USAGE and "stream_options" in err.lower():
            kwargs.pop("stream_options", None)
            try:
                stream_resp = retrying(_create_once)
            except Exception as e2:
                return None, str(e2), progress
        elif is_transient_llm_error(e):
            return None, err, progress
        else:
            return None, err, progress

    def _close_stream() -> None:
        close = getattr(stream_resp, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    content_buf = ""
    tool_acc: dict[int, dict[str, Any]] = {}
    last_tool_hint = ""
    last_live_at = 0.0
    last_narrative_flush = ""
    cancelled = False
    stream_started = time.monotonic()
    tool_arg_chars = 0
    write_file_warned = False
    write_file_path_warned = False
    try:
        for chunk in stream_resp:
            if should_cancel and should_cancel():
                cancelled = True
                break
            progress.elapsed_sec = time.monotonic() - stream_started
            apply_usage(progress, getattr(chunk, "usage", None))
            extra = getattr(chunk, "model_extra", None) or {}
            apply_server_timings(progress, extra.get("timings"))
            if apply_prompt_progress(progress, extra.get("prompt_progress")) and on_live:
                hint = prompt_progress_hint(progress)
                if hint:
                    _emit(hint)
            if not chunk.choices:
                continue
            if chunk.choices[0].finish_reason:
                progress.finish_reason = chunk.choices[0].finish_reason
            delta = chunk.choices[0].delta
            dextra = getattr(delta, "model_extra", None) or {}
            rtxt = dextra.get("reasoning_content") or dextra.get("reasoning")
            if isinstance(rtxt, str) and rtxt:
                if progress.first_token_sec is None:
                    progress.first_token_sec = progress.elapsed_sec
                progress.reasoning_chars += len(rtxt)
                progress.completion_est = chars_to_token_estimate(
                    progress.output_chars + progress.reasoning_chars
                )
                if on_live:
                    now = time.monotonic()
                    if now - last_live_at >= 0.5:
                        last_live_at = now
                        from magent.core.llm_stream_stats import reasoning_hint

                        _emit(reasoning_hint(progress, progress.elapsed_sec))
            if delta.content:
                if progress.first_token_sec is None:
                    progress.first_token_sec = progress.elapsed_sec
                content_buf += delta.content
                progress.output_chars = len(content_buf) + tool_arg_chars
                progress.completion_est = chars_to_token_estimate(
                    progress.output_chars + progress.reasoning_chars
                )
                if on_live:
                    now = time.monotonic()
                    if now - last_live_at >= 0.25:
                        last_live_at = now
                        hint = live_preview_text(content_buf)
                        if hint:
                            _emit(hint)
            if delta.tool_calls:
                if progress.first_token_sec is None:
                    progress.first_token_sec = progress.elapsed_sec
                for tc in delta.tool_calls or []:
                    if tc.function and tc.function.arguments:
                        tool_arg_chars += len(tc.function.arguments)
                progress.output_chars = len(content_buf) + tool_arg_chars
                progress.completion_est = chars_to_token_estimate(
                    progress.output_chars + progress.reasoning_chars
                )
                _merge_tool_deltas(tool_acc, delta.tool_calls)
                names = _tool_names_from_acc(tool_acc)
                joined = ",".join(names)
                if names and joined != last_tool_hint:
                    last_tool_hint = joined
                    if on_live:
                        visible = strip_think_blocks(content_buf).strip()
                        if visible and visible != last_narrative_flush:
                            from magent import config

                            if config.STREAM_VERBOSE:
                                cap = config.STREAM_VERBOSE_LOG_MAX_CHARS
                                flush = (
                                    visible
                                    if len(visible) <= cap
                                    else visible[: cap - 1] + "…"
                                )
                            else:
                                flush = live_preview_text(content_buf)
                            if flush:
                                last_narrative_flush = visible
                                _emit(flush)
                        _emit(f"Preparing tool(s): {', '.join(names)}")
                if on_live and tool_acc:
                    from magent.tools.write_file_guard import write_file_stream_hint

                    for idx in sorted(tool_acc):
                        fn = tool_acc[idx].get("function") or {}
                        name = str(fn.get("name") or "")
                        if name != "write_file":
                            continue
                        args = str(fn.get("arguments") or "")
                        if not write_file_path_warned and len(args) >= 24:
                            path_hint = write_file_stream_hint(workspace, args)
                            if path_hint:
                                write_file_path_warned = True
                                _emit(path_hint)
                                break
                        if (
                            WRITE_FILE_STREAM_WARN_CHARS > 0
                            and not write_file_warned
                            and len(args) >= WRITE_FILE_STREAM_WARN_CHARS
                        ):
                            write_file_warned = True
                            kb = max(1, len(args) // 1024)
                            _emit(
                                f"Large write_file stream (~{kb}KB tool JSON) — "
                                "can take several minutes; Esc to stop."
                            )
                            break
            if tool_acc and on_live:
                now = time.monotonic()
                if now - last_live_at >= 0.5:
                    last_live_at = now
                    names = _tool_names_from_acc(tool_acc)
                    if names:
                        _emit(f"Preparing tool(s): {', '.join(names)}")
    except Exception as e:
        _close_stream()
        return None, str(e), progress
    finally:
        _close_stream()

    if cancelled:
        return None, "Cancelled", progress
    if getattr(stream_resp, "dropped_tools", False):
        tool_acc = {}  # provider says this turn was cut off / declined: run none of its tools

    progress.elapsed_sec = time.monotonic() - stream_started
    if progress.completion_tokens is None and (progress.output_chars or progress.reasoning_chars):
        progress.completion_est = chars_to_token_estimate(
            progress.output_chars + progress.reasoning_chars
        )
    if progress.completion_tokens and progress.elapsed_sec > 0 and not progress.server_timings:
        progress.tokens_per_sec = progress.completion_tokens / progress.elapsed_sec
    try:
        from magent.core.step_trace import on_llm_call

        on_llm_call(progress)
    except Exception:
        pass
    if on_live:
        hint = live_preview_text(content_buf) or (
            f"Preparing tool(s): {', '.join(_tool_names_from_acc(tool_acc))}"
            if tool_acc
            else "Complete"
        )
        _emit(hint)

    tool_calls: list[ChatCompletionMessageToolCall] | None = None
    if tool_acc:
        tool_calls = []
        for idx in sorted(tool_acc):
            slot = tool_acc[idx]
            fn = slot.get("function") or {}
            tool_calls.append(
                ChatCompletionMessageToolCall(
                    id=slot.get("id") or f"call_{idx}",
                    type="function",
                    function=Function(
                        name=fn.get("name") or "",
                        arguments=fn.get("arguments") or "{}",
                    ),
                )
            )

    message = ChatCompletionMessage(
        role="assistant",
        content=content_buf or None,
        tool_calls=tool_calls,
    )
    _record_usage(client, model, progress)
    return message, None, progress


def _record_usage(client: Any, model: str, progress: StreamProgress) -> None:
    """Session token/cost totals (/usage); never breaks a model call."""
    try:
        from magent.core.usage import SESSION
        from magent.providers import provider_of

        SESSION.record(provider_of(client), model, progress)
    except Exception:
        pass
