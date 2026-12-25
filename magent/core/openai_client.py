# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from openai import OpenAI


def create_lm_studio_client() -> OpenAI:
    """OpenAI SDK client for the active provider (llama-server / LM Studio / configured) — no SDK HTTP
    retries (see core/llm_retry). Name kept for callers; see magent/providers."""
    from magent.providers import create_client

    return create_client()