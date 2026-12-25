# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Doctor lines for llama-server context and MAGENT_LLAMA_ARGS."""

from __future__ import annotations

import os
import re

from magent import config
from magent.core import lmstudio


def _profile_default_ctx() -> int:
    if os.environ.get("MAGENT_POWER_PROFILE", "").lower() in ("1", "true", "yes", "high", "max"):
        return 65536
    if os.environ.get("MAGENT_LOW_MEMORY", "").lower() in ("1", "true", "yes", "low"):
        return 24576
    return 49152


def _parse_c_from_args(args: str) -> int | None:
    m = re.search(r"(?:^|\s)-c\s+(\d+)", args)
    return int(m.group(1)) if m else None


def doctor_llama_context_lines() -> list[str]:
    lines: list[str] = []
    effective = lmstudio.model_context_tokens(None)
    if effective:
        lines.append(f"llama-server n_ctx (from /props): {effective}")
    else:
        lines.append("llama-server n_ctx: unknown (server offline or not llama-server)")
    want = _profile_default_ctx()
    custom = os.environ.get("MAGENT_LLAMA_ARGS", "").strip()
    if custom:
        got = _parse_c_from_args(custom)
        if got is not None and got < want:
            lines.append(
                f"MAGENT_LLAMA_ARGS sets -c {got} but profile default is {want} — "
                "unset MAGENT_LLAMA_ARGS or raise -c to use the larger default."
            )
        elif got is None:
            lines.append(
                "MAGENT_LLAMA_ARGS is set (replaces defaults); ensure -c includes "
                f"-fa on -ctk q8_0 -ctv q8_0 if you want the Review 7 profile."
            )
    elif config.LLAMA_SERVER_ENABLED:
        lines.append(f"llama default -c (no MAGENT_LLAMA_ARGS): {want}")
    return lines