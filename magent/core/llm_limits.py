# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from magent import config as _config
from magent.config import (
    CONTEXT_LIMIT_CHARS,
    CONTEXT_LIMIT_TOKENS,
    CONTEXT_RESERVE_TOKENS,
    LLM_MAX_TOKENS,
    LLM_MAX_TOKENS_UNKNOWN_CTX,
    PROMPT_BUDGET_TOKENS,
)


def _tokens_to_chars(tokens: int) -> int:
    return max(8_000, tokens * 4)


def loaded_context_tokens(model_id: str | None) -> int | None:
    if not model_id:
        return None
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


def effective_context_char_limit(model_id: str | None = None) -> int:
    """Best-effort char cap from config + loaded model context."""
    if CONTEXT_LIMIT_TOKENS:
        return _tokens_to_chars(CONTEXT_LIMIT_TOKENS)
    if PROMPT_BUDGET_TOKENS:
        return _tokens_to_chars(PROMPT_BUDGET_TOKENS)
    ctx = loaded_context_tokens(model_id)
    if ctx and ctx >= 2048:
        usable_tokens = _usable_prompt_tokens(model_id, ctx)
        return min(CONTEXT_LIMIT_CHARS, _tokens_to_chars(usable_tokens))
    return CONTEXT_LIMIT_CHARS