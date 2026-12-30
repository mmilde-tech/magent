# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Out-of-memory retry ladder for llama-server (Phase 4.3).

llama.cpp's ``--fit`` already places layers and MoE experts to fit the GPU and RAM. What can still fail is the
context: a ``-c`` too large for the memory left. When llama-server exits while loading with an allocation
error, mAgent starts it again with half the context, down to ``MIN_CTX``, at most ``MAX_RETRIES`` times.
Pure functions here; ``llama_server.ensure_running`` does the restarts.
"""

from __future__ import annotations

import re

MIN_CTX = 8192
MAX_RETRIES = 2
# Used when the args set no -c: llama-server would take the model's trained context (often 128k+).
FIRST_STEP_WITHOUT_CTX = 32768

_OOM_RE = re.compile(
    r"(out of memory|outofdevicememory|cudamalloc failed|failed to allocate|unable to allocate|"
    r"not enough memory|insufficient memory|failed to create context|failed to initialize the context|"
    r"ggml_backend_\w*alloc\w* failed|cannot allocate memory|std::bad_alloc)",
    re.IGNORECASE,
)
_CTX_RE = re.compile(r"(?:^|\s)(?:-c|--ctx-size)(?:\s+|=)(\d+)(?=\s|$)")


def is_oom_log(text: str) -> bool:
    """llama-server log text shows a memory allocation failure."""
    return bool(_OOM_RE.search(text or ""))


def ctx_from_args(args: str) -> int | None:
    m = _CTX_RE.search(args or "")
    n = int(m.group(1)) if m else 0
    return n or None


def next_ctx(current: int | None) -> int | None:
    """Next smaller context, or None when already at the floor."""
    if not current:
        return FIRST_STEP_WITHOUT_CTX
    if current <= MIN_CTX:
        return None
    return max(MIN_CTX, (current // 2) // 1024 * 1024)


def with_ctx(args: str, ctx: int) -> str:
    """``args`` with its ``-c`` / ``--ctx-size`` set to ``ctx`` (added when missing)."""
    args = args or ""
    if _CTX_RE.search(args):
        return _CTX_RE.sub(lambda m: m.group(0).replace(m.group(1), str(ctx)), args, count=1)
    return f"{args} -c {ctx}".strip()
