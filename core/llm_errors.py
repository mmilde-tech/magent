# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from config import LLM_TIMEOUT_SEC, LLAMA_SERVER_ENABLED, MODEL_SERVER_NAME


def friendly_llm_error(err: str | None) -> str | None:
    if not err:
        return err
    low = err.lower()
    if "timed out" in low or "timeout" in low:
        return (
            f"{MODEL_SERVER_NAME} request timed out (limit ~{LLM_TIMEOUT_SEC}s). "
            "Heavy models or large tool output in context slow the first token — "
            "try /clear, read_file with start_line/end_line, a smaller quant, "
            "or set MAGENT_LLM_TIMEOUT_SEC higher."
        )
    if "connection" in low:
        if LLAMA_SERVER_ENABLED:
            return (
                "Connection error talking to llama-server. "
                "The coder process may have crashed mid-session (/new does not restart it). "
                "Try /server (or /server restart), wait for 'online', then resend; "
                "/serverlog for OOM; /clear only shrinks context."
            )
        return (
            f"Connection error talking to {MODEL_SERVER_NAME}. "
            "Check that LM Studio local server is running on MAGENT_LM_STUDIO_HOST."
        )
    return err