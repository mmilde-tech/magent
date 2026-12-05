# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import re

from config import THINK_TAG_NAMES

_THINK_OPEN = re.compile(
    r"(?i)\b(?:" + "|".join(re.escape(t) for t in THINK_TAG_NAMES) + r")\b"
)
_CLOSE_FOR = {
    name: re.compile(rf"(?i)</{re.escape(name)}>")
    for name in THINK_TAG_NAMES
}


def strip_think_blocks(text: str) -> str:
    out = text
    for name in THINK_TAG_NAMES:
        pat = rf"(?s)<{re.escape(name)}\b.*?(?:</{re.escape(name)}>|$)"
        out = re.sub(pat, "", out, flags=re.I)
    return out.strip()


def is_reasoning_only_reply(text: str) -> bool:
    """Model returned content that is entirely inside reasoning tags (no visible answer)."""
    return bool((text or "").strip()) and not strip_think_blocks(text).strip()


def inside_think_block(text: str) -> bool:
    """True while model is still inside an unclosed reasoning block."""
    if not text:
        return False
    open_m = _THINK_OPEN.search(text)
    if not open_m:
        return False
    # Which tag opened
    tag = open_m.group(0).lower()
    for name in THINK_TAG_NAMES:
        if tag == name.lower():
            tail = text[open_m.start() :]
            return _CLOSE_FOR[name].search(tail) is None
    return False