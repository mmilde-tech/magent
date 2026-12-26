# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Claude (Anthropic Messages API) behind the small OpenAI-client surface the agent loop uses.

``AnthropicChatClient.chat.completions.create(**openai_kwargs)`` translates OpenAI chat dicts to a native
Messages request (official ``anthropic`` SDK) and returns OpenAI-shaped results — a response object, or an
iterator of chunk objects when ``stream=True`` — so ``core/llm_chat.complete_chat`` runs unchanged.

Rules this adapter follows (Claude API, Dec 2026):
- adaptive thinking (``display: "summarized"`` so the UI can show progress), depth via ``output_config.effort``
  set explicitly; never ``temperature`` / ``top_p`` / ``top_k``, never forced ``tool_choice``;
- tool results of one step go back in one user message; images become image blocks;
- tools get ``eager_input_streaming`` when streaming; tool input stays the raw JSON text so mAgent's own
  argument parsing / required-argument checks validate it; no tool runs after ``max_tokens``, ``refusal`` or
  ``schema_enforcement_failed``;
- top-level prompt caching; server-side refusal fallbacks on the Claude API (``MAGENT_CLAUDE_FALLBACKS=0``
  turns them off);
- earlier thinking blocks are **not** replayed: mAgent's context manager rewrites history (system prompt
  refresh, collapsed tool results), which would fail the API's history check. Dropping all thinking blocks is
  allowed. Faithful replay arrives with append-only context (V1 plan, Phase 5).
- the SDK retries by itself; callers must not add another retry layer.
"""

from __future__ import annotations

import json
import os
import time
from types import SimpleNamespace
from typing import Any, Iterator

DEFAULT_MODEL = "claude-opus-5-6"
STREAM_MAX_TOKENS = 64000
FALLBACK_BETA = "server-side-fallback-2026-07-01"
_EFFORTS = ("low", "medium", "high", "xhigh", "max")
_NO_TOOL_STOPS = ("max_tokens", "refusal", "schema_enforcement_failed")


class ClaudeUnavailable(RuntimeError):
    pass


# --- request translation ---------------------------------------------------------------------------


def _text_of(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts = []
    for p in content if isinstance(content, list) else [content]:
        if isinstance(p, dict) and p.get("type") == "text":
            parts.append(str(p.get("text") or ""))
    return "\n".join(parts)


def _image_block(url: str) -> dict[str, Any] | None:
    if url.startswith("data:") and ";base64," in url:
        head, data = url.split(",", 1)
        media = head[5:].split(";", 1)[0] or "image/png"
        return {"type": "image", "source": {"type": "base64", "media_type": media, "data": data}}
    if url.startswith(("http://", "https://")):
        return {"type": "image", "source": {"type": "url", "url": url}}
    return None


def _user_blocks(content: Any) -> list[dict[str, Any]]:
    if content is None:
        return []
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    blocks: list[dict[str, Any]] = []
    for p in content if isinstance(content, list) else [content]:
        if not isinstance(p, dict):
            continue
        if p.get("type") == "text" and p.get("text"):
            blocks.append({"type": "text", "text": str(p["text"])})
        elif p.get("type") == "image_url":
            url = p.get("image_url", {}).get("url") if isinstance(p.get("image_url"), dict) else p.get("image_url")
            img = _image_block(str(url or ""))
            if img:
                blocks.append(img)
    return blocks


def _tool_input(arguments: Any) -> dict[str, Any]:
    if isinstance(arguments, dict):
        return arguments
    try:
        val = json.loads(arguments or "{}")
    except (TypeError, ValueError):
        return {}
    return val if isinstance(val, dict) else {}


def _tool_calls_of(msg: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") if isinstance(tc, dict) else getattr(tc, "function", None)
        if isinstance(fn, dict):
            name, args = fn.get("name"), fn.get("arguments")
        else:
            name, args = getattr(fn, "name", ""), getattr(fn, "arguments", "")
        tc_id = tc.get("id") if isinstance(tc, dict) else getattr(tc, "id", "")
        out.append({"type": "tool_use", "id": str(tc_id), "name": str(name or ""), "input": _tool_input(args)})
    return out


def translate_messages(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """OpenAI chat dicts → (system text, Anthropic messages). Unknown keys are dropped."""
    system_parts: list[str] = []
    out: list[dict[str, Any]] = []
    seen_turn = False

    def push(role: str, blocks: list[dict[str, Any]]) -> None:
        if not blocks:
            return
        if out and out[-1]["role"] == role:
            prev = out[-1]["content"]
            # tool_result blocks must lead a user message; keep them in front when merging.
            if role == "user" and any(b.get("type") == "tool_result" for b in blocks):
                results = [b for b in prev if b.get("type") == "tool_result"]
                rest = [b for b in prev if b.get("type") != "tool_result"]
                new_results = [b for b in blocks if b.get("type") == "tool_result"]
                new_rest = [b for b in blocks if b.get("type") != "tool_result"]
                out[-1]["content"] = results + new_results + rest + new_rest
            else:
                prev.extend(blocks)
        else:
            out.append({"role": role, "content": list(blocks)})

    for m in messages:
        role = m.get("role")
        if role == "system":
            text = _text_of(m.get("content"))
            if not seen_turn:
                if text:
                    system_parts.append(text)
            elif text:
                push("user", [{"type": "text", "text": f"[System note]\n{text}"}])
            continue
        seen_turn = True
        if role == "user":
            push("user", _user_blocks(m.get("content")))
        elif role == "assistant":
            blocks: list[dict[str, Any]] = []
            text = _text_of(m.get("content"))
            if text.strip():
                blocks.append({"type": "text", "text": text})
            blocks.extend(_tool_calls_of(m))
            push("assistant", blocks)
        elif role == "tool":
            content = _text_of(m.get("content")) or "(no output)"
            push("user", [{"type": "tool_result", "tool_use_id": str(m.get("tool_call_id") or ""), "content": content}])

    _pair_tool_results(out)
    if out and out[0]["role"] != "user":
        out.insert(0, {"role": "user", "content": [{"type": "text", "text": "(continue)"}]})
    if out and out[-1]["role"] == "assistant":
        # No assistant prefill on current models: ask the model to go on instead.
        out.append({"role": "user", "content": [{"type": "text", "text": "Continue."}]})
    return "\n\n".join(system_parts), out


def _pair_tool_results(out: list[dict[str, Any]]) -> None:
    """Every tool_use needs a tool_result in the next user turn; results without a call are dropped."""
    for i, msg in enumerate(out):
        if msg["role"] != "assistant":
            continue
        ids = [b["id"] for b in msg["content"] if b.get("type") == "tool_use"]
        if not ids:
            continue
        nxt = out[i + 1] if i + 1 < len(out) and out[i + 1]["role"] == "user" else None
        if nxt is None:
            nxt = {"role": "user", "content": []}
            out.insert(i + 1, nxt)
        have = {b.get("tool_use_id") for b in nxt["content"] if b.get("type") == "tool_result"}
        missing = [
            {"type": "tool_result", "tool_use_id": tid, "content": "(not run)", "is_error": True}
            for tid in ids
            if tid not in have
        ]
        nxt["content"][:0] = missing
    for i, msg in enumerate(out):
        if msg["role"] != "user":
            continue
        prev_ids = set()
        if i > 0 and out[i - 1]["role"] == "assistant":
            prev_ids = {b["id"] for b in out[i - 1]["content"] if b.get("type") == "tool_use"}
        msg["content"] = [
            b for b in msg["content"] if b.get("type") != "tool_result" or b.get("tool_use_id") in prev_ids
        ] or [{"type": "text", "text": "(continue)"}]


def translate_tools(tools: list[dict[str, Any]] | None, *, stream: bool) -> list[dict[str, Any]]:
    out = []
    for t in tools or []:
        fn = t.get("function") if isinstance(t, dict) else None
        if not isinstance(fn, dict) or not fn.get("name"):
            continue
        schema = fn.get("parameters") if isinstance(fn.get("parameters"), dict) else None
        tool: dict[str, Any] = {
            "name": str(fn["name"]),
            "description": str(fn.get("description") or ""),
            "input_schema": schema or {"type": "object", "properties": {}},
        }
        if stream:
            tool["eager_input_streaming"] = True
        out.append(tool)
    return out


def effort_for(thinking: Any) -> str:
    """Explicit effort (default on current Opus is medium): planning/thinking steps high, edit steps medium."""
    forced = os.environ.get("MAGENT_CLAUDE_EFFORT", "").strip().lower()
    if forced in _EFFORTS:
        return forced
    return "medium" if thinking is False else "high"


def build_request(kwargs: dict[str, Any], *, use_fallbacks: bool) -> dict[str, Any]:
    stream = bool(kwargs.get("stream"))
    system, messages = translate_messages(list(kwargs.get("messages") or []))
    extra = kwargs.get("extra_body") or {}
    max_tokens = int(os.environ.get("MAGENT_CLAUDE_MAX_TOKENS", "0") or 0)
    if max_tokens <= 0:
        max_tokens = STREAM_MAX_TOKENS if stream else max(16000, int(kwargs.get("max_tokens") or 0))
    req: dict[str, Any] = {
        "model": kwargs.get("model") or DEFAULT_MODEL,
        "max_tokens": max_tokens,
        "messages": messages,
        "thinking": {"type": "adaptive", "display": "summarized"},
        "output_config": {"effort": extra.get("magent_effort") or effort_for(extra.get("magent_thinking"))},
        "cache_control": {"type": "ephemeral"},
    }
    if system:
        req["system"] = system
    tools = translate_tools(kwargs.get("tools"), stream=stream)
    if tools:
        req["tools"] = tools
        req["tool_choice"] = {"type": "auto"}  # forced any/tool is a 400 on current models
    if use_fallbacks:
        req["betas"] = [FALLBACK_BETA]
        req["fallbacks"] = "default"
    return req


# --- response translation ------------------------------------------------------------------------


def _usage(prompt: int, completion: int, cache_read: int = 0, cache_write: int = 0) -> SimpleNamespace:
    total_in = prompt + cache_read + cache_write
    return SimpleNamespace(
        prompt_tokens=total_in,
        completion_tokens=completion,
        total_tokens=total_in + completion,
        cache_read_input_tokens=cache_read,
        cache_creation_input_tokens=cache_write,
    )


def _finish(stop: str | None, has_tools: bool) -> str:
    if stop == "tool_use" and has_tools:
        return "tool_calls"
    if stop == "max_tokens":
        return "length"
    if stop in ("refusal", "schema_enforcement_failed"):
        return "content_filter"
    return "stop"


def _stop_note(stop: str | None, details: Any) -> str:
    if stop == "refusal":
        cat = getattr(details, "category", None) if details is not None else None
        why = getattr(details, "explanation", None) if details is not None else None
        bits = ", ".join(str(x) for x in (cat, why) if x)
        return f"\n\n[Claude declined this request{': ' + bits if bits else ''}.]"
    if stop == "schema_enforcement_failed":
        return "\n\n[Claude's tool call did not match the tool schema; no tool was run. Try again.]"
    return ""


def _message(content: str, tool_calls: list[dict[str, Any]]):
    from openai.types.chat import ChatCompletionMessage
    from openai.types.chat.chat_completion_message_tool_call import ChatCompletionMessageToolCall, Function

    calls = [
        ChatCompletionMessageToolCall(
            id=tc["id"], type="function", function=Function(name=tc["name"], arguments=tc["arguments"] or "{}")
        )
        for tc in tool_calls
    ] or None
    return ChatCompletionMessage(role="assistant", content=content or None, tool_calls=calls)


def to_openai_response(msg: Any) -> SimpleNamespace:
    text, calls = [], []
    for block in getattr(msg, "content", None) or []:
        btype = getattr(block, "type", "")
        if btype == "text":
            text.append(block.text)
        elif btype == "tool_use":
            calls.append({"id": block.id, "name": block.name, "arguments": json.dumps(block.input or {})})
    stop = getattr(msg, "stop_reason", None)
    if stop in _NO_TOOL_STOPS:
        calls = []
    content = "".join(text) + _stop_note(stop, getattr(msg, "stop_details", None))
    u = getattr(msg, "usage", None)
    usage = _usage(
        getattr(u, "input_tokens", 0) or 0,
        getattr(u, "output_tokens", 0) or 0,
        getattr(u, "cache_read_input_tokens", 0) or 0,
        getattr(u, "cache_creation_input_tokens", 0) or 0,
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(message=_message(content, calls), finish_reason=_finish(stop, bool(calls)))],
        usage=usage,
        model=getattr(msg, "model", ""),
    )


def _chunk(*, content: str | None = None, reasoning: str | None = None, tool_calls: list | None = None,
           finish: str | None = None, usage: Any = None) -> SimpleNamespace:
    delta = SimpleNamespace(
        content=content,
        tool_calls=tool_calls,
        role="assistant",
        model_extra={"reasoning_content": reasoning} if reasoning else {},
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=delta, finish_reason=finish)],
        usage=usage,
        model_extra={},
    )


def _tool_delta(index: int, *, tc_id: str | None = None, name: str | None = None, args: str | None = None):
    return [SimpleNamespace(index=index, id=tc_id, function=SimpleNamespace(name=name, arguments=args))]


class _Stream:
    """Iterator of OpenAI-style chunks from raw Anthropic stream events."""

    def __init__(self, raw: Any) -> None:
        self._raw = raw
        self.dropped_tools = False  # read by core/llm_chat: tool calls of this turn must not run

    def close(self) -> None:
        close = getattr(self._raw, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    def __iter__(self) -> Iterator[SimpleNamespace]:
        tool_index: dict[int, int] = {}  # Anthropic block index → OpenAI tool_calls index
        n_tools = 0
        stop = None
        stop_details = None
        usage_in = usage_out = cache_read = cache_write = 0
        for ev in self._raw:
            et = getattr(ev, "type", "")
            if et == "message_start":
                u = getattr(getattr(ev, "message", None), "usage", None)
                usage_in = getattr(u, "input_tokens", 0) or 0
                cache_read = getattr(u, "cache_read_input_tokens", 0) or 0
                cache_write = getattr(u, "cache_creation_input_tokens", 0) or 0
            elif et == "content_block_start":
                block = getattr(ev, "content_block", None)
                if getattr(block, "type", "") == "tool_use":
                    tool_index[ev.index] = n_tools
                    yield _chunk(tool_calls=_tool_delta(n_tools, tc_id=block.id, name=block.name, args=""))
                    n_tools += 1
            elif et == "content_block_delta":
                d = getattr(ev, "delta", None)
                dt = getattr(d, "type", "")
                if dt == "text_delta" and d.text:
                    yield _chunk(content=d.text)
                elif dt == "thinking_delta" and getattr(d, "thinking", ""):
                    yield _chunk(reasoning=d.thinking)
                elif dt == "input_json_delta" and ev.index in tool_index:
                    yield _chunk(tool_calls=_tool_delta(tool_index[ev.index], args=d.partial_json))
            elif et == "message_delta":
                d = getattr(ev, "delta", None)
                stop = getattr(d, "stop_reason", None) or stop
                stop_details = getattr(d, "stop_details", None) or stop_details
                u = getattr(ev, "usage", None)
                usage_out = getattr(u, "output_tokens", 0) or usage_out
        note = _stop_note(stop, stop_details)
        if stop in _NO_TOOL_STOPS and n_tools:
            # Never run tools of a cut-off or declined turn: tell the loop there are none.
            yield _chunk(tool_calls=None, content=note or "\n\n[Output was cut off; no tool was run.]",
                         finish="length" if stop == "max_tokens" else "content_filter",
                         usage=_usage(usage_in, usage_out, cache_read, cache_write))
            self.dropped_tools = True
            return
        if note:
            yield _chunk(content=note)
        yield _chunk(finish=_finish(stop, n_tools > 0), usage=_usage(usage_in, usage_out, cache_read, cache_write))


# --- client --------------------------------------------------------------------------------------


class _Completions:
    def __init__(self, owner: "AnthropicChatClient") -> None:
        self._owner = owner

    def create(self, **kwargs: Any):
        return self._owner._create(kwargs)


def default_model(platform: str = "") -> str:
    """Bedrock (bedrock-mantle) uses ``anthropic.``-prefixed ids and does not serve Opus 5.6."""
    if platform == "bedrock":
        return "anthropic.claude-opus-5-5"
    return DEFAULT_MODEL


class _NoModelsApi:
    """Bedrock and Vertex have no Models API: the configured model is used as-is."""

    def __init__(self, where: str) -> None:
        self._where = where

    def list(self, *a: Any, **k: Any):
        raise ClaudeUnavailable(f"{self._where} has no model list; set model = \"...\" for this provider.")

    def retrieve(self, *a: Any, **k: Any):
        self.list()


def _platform_client(anthropic: Any, platform: str, options: dict[str, str], timeout: float):
    try:
        if platform == "bedrock":
            args: dict[str, Any] = {"timeout": timeout}
            if options.get("region"):
                args["aws_region"] = options["region"]
            if options.get("aws_profile"):
                args["aws_profile"] = options["aws_profile"]
            return anthropic.AnthropicBedrockMantle(**args)
        return anthropic.AnthropicVertex(
            project_id=options.get("project_id") or None,
            region=options.get("region") or "global",
            timeout=timeout,
        )
    except ImportError as exc:
        extra = "bedrock" if platform == "bedrock" else "vertex"
        raise ClaudeUnavailable(f"Install the {extra} extra: pip install \"anthropic[{extra}]\"") from exc
    except Exception as exc:  # missing region / project / credentials: say so plainly
        raise ClaudeUnavailable(f"Cannot set up the {platform} client: {exc}") from exc


class AnthropicChatClient:
    def __init__(
        self,
        *,
        api_key: str = "",
        base_url: str = "",
        timeout: float = 600.0,
        platform: str = "",
        options: dict[str, str] | None = None,
    ) -> None:
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise ClaudeUnavailable("The 'anthropic' package is missing: pip install anthropic") from exc
        self.platform = platform
        self.chat = SimpleNamespace(completions=_Completions(self))
        if platform in ("bedrock", "vertex"):
            self._client = _platform_client(anthropic, platform, options or {}, timeout)
            self._custom_url = True  # no server-side fallbacks on cloud platforms
            self.models = _NoModelsApi("Amazon Bedrock" if platform == "bedrock" else "Vertex AI")
            self.base_url = str(getattr(self._client, "base_url", "") or platform)
            return
        args: dict[str, Any] = {"timeout": timeout}
        if api_key:
            args["api_key"] = api_key  # else: ANTHROPIC_API_KEY / `ant auth login` profile (zero-arg client)
        if base_url:
            args["base_url"] = base_url
        self._client = anthropic.Anthropic(**args)
        self._custom_url = bool(base_url)
        self.models = self._client.models
        self.base_url = base_url or "https://api.anthropic.com"

    def _use_fallbacks(self) -> bool:
        if self._custom_url:  # proxies, gateways and cloud platforms may not know the beta
            return False
        return os.environ.get("MAGENT_CLAUDE_FALLBACKS", "1").strip().lower() not in ("0", "false", "no", "off")

    def _create(self, kwargs: dict[str, Any]):
        use_fallbacks = self._use_fallbacks()
        req = build_request(kwargs, use_fallbacks=use_fallbacks)
        api = self._client.beta.messages if use_fallbacks else self._client.messages
        started = time.monotonic()
        if kwargs.get("stream"):
            raw = api.create(**req, stream=True)
            return _Stream(raw)
        msg = api.create(**req)
        resp = to_openai_response(msg)
        resp.elapsed_sec = time.monotonic() - started
        return resp
