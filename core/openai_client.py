# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from openai import OpenAI

from config import LLM_TIMEOUT_SEC, LM_STUDIO_API_KEY, LM_STUDIO_BASE_URL


def create_lm_studio_client() -> OpenAI:
    """OpenAI SDK client for LM Studio — no SDK HTTP retries (see core/llm_retry)."""
    return OpenAI(
        base_url=LM_STUDIO_BASE_URL,
        api_key=LM_STUDIO_API_KEY,
        timeout=LLM_TIMEOUT_SEC,
        max_retries=0,
    )