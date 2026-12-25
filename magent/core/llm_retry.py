# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Retry transient LM Studio / HTTP errors between mAgent and the local server."""

from __future__ import annotations

import re
import time
from typing import Callable, TypeVar

from magent import config

_T = TypeVar("_T")

_TRANSIENT_MARKERS = (
    "connection",
    "connect",
    "refused",
    "reset",
    "broken pipe",
    "timed out",
    "timeout",
    "temporarily unavailable",
    "service unavailable",
    "502",
    "503",
    "504",
    "524",
    "econnreset",
    "econnrefused",
    "network",
    "server error",
)

# Do not retry client/model errors (bad request, unload, context).
_NON_RETRY_MARKERS = (
    "400",
    "401",
    "403",
    "404",
    "invalid",
    "model_not_found",
    "not loaded",
    "context length",
    "maximum context",
    "cancelled",
    "cancel",
)


def is_transient_llm_error(err: str | Exception | None) -> bool:
    if err is None:
        return False
    low = str(err).lower()
    if any(m in low for m in _NON_RETRY_MARKERS):
        return False
    if any(m in low for m in _TRANSIENT_MARKERS):
        return True
    # OpenAI SDK: APIConnectionError, APITimeoutError class names in message
    if re.search(r"\b(api)?connectionerror|apitimeouterror|internalservererror\b", low):
        return True
    return False


def call_with_llm_retries(
    fn: Callable[[], _T],
    *,
    attempts: int | None = None,
    base_delay_sec: float | None = None,
    on_retry: Callable[[int, str], None] | None = None,
) -> _T:
    """Run fn(); on transient failures sleep with exponential backoff and retry."""
    max_attempts = max(1, attempts if attempts is not None else config.LLM_HTTP_RETRY_COUNT)
    base = base_delay_sec if base_delay_sec is not None else config.LLM_HTTP_RETRY_BASE_SEC
    last_exc: BaseException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt >= max_attempts or not is_transient_llm_error(exc):
                raise
            delay = base * (2 ** (attempt - 1))
            if on_retry:
                on_retry(attempt, str(exc))
            time.sleep(delay)
    assert last_exc is not None
    raise last_exc