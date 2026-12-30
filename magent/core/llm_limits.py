# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from magent import config as _config
from magent.config import (
    CONTEXT_LIMIT_TOKENS,
    CONTEXT_RESERVE_TOKENS,
    LLM_MAX_TOKENS,
    LLM_MAX_TOKENS_UNKNOWN_CTX,
    PROMPT_BUDGET_TOKENS,
)


def _tokens_to_chars(tokens: int) -> int:
    return max(8_000, tokens * 4)


def loaded_context_tokens(model_id: str | None) -> int | None:
    """Context window of the model in use: the configured provider's own figure, else the local server's."""
    if not model_id:
        return None
    from magent.providers import active_provider
    from magent.providers.registry import ProviderError

    try:
        provider = active_provider()
    except ProviderError:
        provider = None
    if provider is not None and not provider.implicit and provider.kind not in ("llama-server", "lmstudio"):
        from magent.providers.model_info import context_tokens

        return context_tokens(provider, model_id)
    from magent.core import lmstudio

    return lmstudio.model_context_tokens(model_id)


def effective_structured_repair_max_tokens(model_id: str | None) -> int:
    """Tight cap for structured tool repair — avoids long hangs on big max_tokens."""
    base = effective_llm_max_tokens(model_id)
    from magent.config import LLAMA_STRUCTURED_REPAIR_MAX_TOKENS

    return min(base, max(512, LLAMA_STRUCTURED_REPAIR_MAX_TOKENS))


def effective_llm_max_tokens(model_id: str | None) -> int:
    """Cap completion tokens — agent steps rarely need a huge max_tokens."""
    ctx = loaded_context_tokens(model_id)
    if not ctx:
        return LLM_MAX_TOKENS_UNKNOWN_CTX
    if ctx >= 40960:
        cap = min(LLM_MAX_TOKENS, max(8192, ctx // 4))
    else:
        cap = min(LLM_MAX_TOKENS, max(512, ctx // 8))
    return cap


def _usable_prompt_tokens(model_id: str | None, ctx: int) -> int:
    max_out = effective_llm_max_tokens(model_id)
    headroom = 1024 if _config.LLAMA_SERVER_ENABLED else 512
    return max(512, ctx - CONTEXT_RESERVE_TOKENS - max_out - headroom)


# History cap when the context window is unknown and no ceiling is set (large/frontier tiers).
UNKNOWN_CONTEXT_CHARS = 120_000


def effective_context_char_limit(model_id: str | None = None) -> int:
    """Best-effort char cap from config + loaded model context.

    ``config.CONTEXT_LIMIT_CHARS`` is read live (model tiers change it); 0 = no fixed ceiling, the real
    context window alone decides.
    """
    if CONTEXT_LIMIT_TOKENS:
        return _tokens_to_chars(CONTEXT_LIMIT_TOKENS)
    if PROMPT_BUDGET_TOKENS:
        return _tokens_to_chars(PROMPT_BUDGET_TOKENS)
    ceiling = int(_config.CONTEXT_LIMIT_CHARS or 0)
    ctx = loaded_context_tokens(model_id)
    if ctx and ctx >= 2048:
        window_chars = _tokens_to_chars(_usable_prompt_tokens(model_id, ctx))
        return min(ceiling, window_chars) if ceiling > 0 else window_chars
    return ceiling if ceiling > 0 else UNKNOWN_CONTEXT_CHARS