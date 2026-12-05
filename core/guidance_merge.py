# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Merge harness nudges queued in one tool batch (priority + dedup + cap)."""

from __future__ import annotations

_GUIDANCE_MAX_CHARS = 600


def guidance_priority(note: str) -> int:
    low = note.lower()
    if "syntax" in low or "validate_syntax" in low:
        return 0
    if "test" in low and ("regress" in low or "fail" in low):
        return 1
    if "edit" in low and ("fail" in low or "ladder" in low or "error" in low):
        return 2
    return 3


def merge_guidance_notes(notes: list[str], *, max_chars: int = _GUIDANCE_MAX_CHARS) -> str:
    if not notes:
        return ""
    if len(notes) == 1:
        body = notes[0]
    else:
        ordered: list[str] = []
        seen: set[str] = set()
        for note in sorted(notes, key=guidance_priority):
            key = note.strip()
            if not key or key in seen:
                continue
            seen.add(key)
            ordered.append(key)
        body = "\n\n".join(ordered)
    if len(body) <= max_chars:
        return body
    return body[: max_chars - 1].rstrip() + "…"