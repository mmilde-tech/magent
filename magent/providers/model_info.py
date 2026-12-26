# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Context window of a configured provider's model, read from the provider (never hard-coded).

- Claude API: Models API ``max_input_tokens``.
- OpenAI-compatible services: the ``/models`` entry, when it carries a size (OpenRouter ``context_length``,
  Groq/Together ``context_window``, vLLM ``max_model_len`` ...).
- Ollama, Bedrock, Vertex: unknown here (Ollama's real window is its ``num_ctx``, not the model maximum) →
  None, so mAgent keeps its normal context budget.
Results (also failures) are cached per provider and model for the process.
"""

from __future__ import annotations

import threading
from typing import Any

from magent.providers.base import Provider

_SIZE_KEYS = ("max_input_tokens", "context_length", "context_window", "max_model_len", "max_context_length")
_cache: dict[tuple[str, str, str, str], int | None] = {}
_lock = threading.Lock()


def _as_int(val: Any) -> int | None:
    try:
        n = int(val)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _field(obj: Any, key: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(key)
    val = getattr(obj, key, None)
    if val is None:
        extra = getattr(obj, "model_extra", None) or {}
        val = extra.get(key)
    return val


def _lookup(provider: Provider, model_id: str) -> int | None:
    from magent.providers.registry import create_client

    client = create_client(provider)
    if provider.kind == "anthropic":
        if provider.platform:
            return None
        return _as_int(_field(client.models.retrieve(model_id), "max_input_tokens"))
    for m in client.models.list():
        if getattr(m, "id", None) != model_id:
            continue
        for key in _SIZE_KEYS:
            n = _as_int(_field(m, key))
            if n:
                return n
        return None
    return None


def context_tokens(provider: Provider, model_id: str | None) -> int | None:
    """Model context window in tokens, or None when the provider does not say."""
    if not model_id or provider.implicit or provider.kind in ("llama-server", "lmstudio", "ollama"):
        return None
    key = (provider.name, provider.kind, provider.base_url, model_id)
    with _lock:
        if key in _cache:
            return _cache[key]
    try:
        n = _lookup(provider, model_id)
    except Exception:
        n = None
    with _lock:
        _cache[key] = n
    return n


def clear_cache() -> None:
    with _lock:
        _cache.clear()
