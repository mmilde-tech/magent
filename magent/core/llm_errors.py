# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from magent import config
from magent.config import LLM_TIMEOUT_SEC


def is_context_size_llm_error(err: str | None) -> bool:
    if not err:
        return False
    low = err.lower()
    return (
        "exceed_context" in low
        or "exceeds the available context" in low
        or ("context size" in low and "exceed" in low)
        or ("maximum context" in low and "exceed" in low)
    )


def friendly_llm_error(err: str | None) -> str | None:
    if not err:
        return err
    low = err.lower()
    if "timed out" in low or "timeout" in low:
        return (
            f"{config.MODEL_SERVER_NAME} request timed out (limit ~{LLM_TIMEOUT_SEC}s). "
            "Heavy models or large tool output in context slow the first token — "
            "try /clear, read_file with start_line/end_line, a smaller quant, "
            "or set MAGENT_LLM_TIMEOUT_SEC higher."
        )
    if "requires data sharing" in low:
        return (
            f"{err}\nThis model needs data sharing turned on in your Google Cloud project "
            "(Model Garden). Or use model = \"claude-opus-5-5\" for this provider."
        )
    if "credit balance is too low" in low:
        return f"{err}\nAdd credits under Billing in the Claude Console, or switch provider: magent provider use NAME"
    if is_context_size_llm_error(err):
        return (
            "Context window full on the model server. mAgent should auto-compact on the next "
            "turn; use /clear between unrelated tasks, or raise n_ctx in llama-server args."
        )
    if "connection" in low:
        if config.LLAMA_SERVER_ENABLED:
            return (
                "Connection error talking to llama-server. "
                "The coder process may have crashed mid-session (/new does not restart it). "
                "Try /server (or /server restart), wait for 'online', then resend; "
                "/serverlog for OOM; /clear only shrinks context."
            )
        return (
            f"Connection error talking to {config.MODEL_SERVER_NAME}. "
            "Check that LM Studio local server is running on MAGENT_LM_STUDIO_HOST."
        )
    return err