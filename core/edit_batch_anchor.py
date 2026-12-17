# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Apply an edit_file batch against the file the model read, not the half-edited file.

A model writes every old_string of a batch from one read_file. Applied in order, an early
edit can add a second copy of a later edit's old_string (move a line from A to B), or change
text the later edit names; the batch then fails although each edit was clear on the file
the model saw. Applied bottom-to-top, the text above each edit is still the original, so
each edit can be made unique by prefixing lines that precede it in the original.
"""

from __future__ import annotations

from typing import Callable


def _norm(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def plan_anchored(original: str, edits: list[dict]) -> list[tuple[int, str, str]] | None:
    """Return (offset, old, new) per edit, bottom-first, when each old_string is unique in
    ``original`` and no two overlap; else None."""
    src = _norm(original)
    spans: list[tuple[int, str, str]] = []
    for item in edits:
        if not isinstance(item, dict) or item.get("replace_all") or item.get("end_string"):
            return None
        old = _norm(str(item.get("old_string") or ""))
        new = _norm(str(item.get("new_string") if item.get("new_string") is not None else ""))
        if not old or src.count(old) != 1:
            return None
        spans.append((src.find(old), old, new))
    spans.sort(key=lambda s: s[0])
    for (a, old_a, _), (b, _, _) in zip(spans, spans[1:]):
        if a + len(old_a) > b:
            return None
    return list(reversed(spans))


def unique_prefix(original: str, current: str, offset: int, old: str) -> str | None:
    """Shortest run of whole original lines before ``offset`` that makes prefix+old unique in
    ``current``. Valid only while nothing above ``offset`` has been edited."""
    src = _norm(original)
    if current.count(old) == 1:
        return ""
    start = offset
    while start > 0:
        start = src.rfind("\n", 0, start - 1) + 1 if start > 1 else 0
        prefix = src[start:offset]
        if current.count(prefix + old) == 1:
            return prefix
    return None


def apply_anchored(
    original: str,
    edits: list[dict],
    read_current: Callable[[], str],
    apply_one: Callable[[str, str], dict],
) -> dict | None:
    """Apply ``edits`` bottom-to-top through ``apply_one(old, new)``.

    Returns None when the batch cannot be anchored (caller keeps its own error), the first
    failing step result, or ``{"success": True, "match_modes": [...]}``.
    """
    plan = plan_anchored(original, edits)
    if plan is None:
        return None
    modes: list[str] = []
    for offset, old, new in plan:
        prefix = unique_prefix(original, _norm(read_current()), offset, old)
        if prefix is None:
            return None
        step = apply_one(prefix + old, prefix + new)
        if not step.get("success"):
            return step
        modes.append(str(step.get("match_mode") or "exact"))
    return {"success": True, "match_modes": modes}
