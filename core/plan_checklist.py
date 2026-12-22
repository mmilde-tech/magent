# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Parse the update_plan markdown checklist into steps for UIs (Desktop plan card).

Pure text parsing — no model call. Checkbox lines (`- [ ]`, `- [x]`, `1. [ ]`) are steps;
a plan with no checkboxes falls back to its plain bullet / numbered lines (all open).
"""

from __future__ import annotations

import re

MAX_PLAN_STEPS = 20
MAX_STEP_CHARS = 160

_CHECKBOX = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[([ xX✓~-])\]\s+(.+?)\s*$")
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.+?)\s*$")


def _clean(text: str) -> str:
    t = re.sub(r"\*\*|__|`", "", text).strip()
    if len(t) > MAX_STEP_CHARS:
        t = t[: MAX_STEP_CHARS - 1].rstrip() + "…"
    return t


def parse_plan_checklist(text: str) -> list[dict[str, object]]:
    """Return ``[{"text": str, "done": bool}, ...]`` from a markdown checklist."""
    steps: list[dict[str, object]] = []
    for line in (text or "").splitlines():
        m = _CHECKBOX.match(line)
        if m:
            body = _clean(m.group(2))
            if body:
                steps.append({"text": body, "done": m.group(1) in "xX✓"})
    if not steps:
        for line in (text or "").splitlines():
            m = _BULLET.match(line)
            if m:
                body = _clean(m.group(1))
                if body:
                    steps.append({"text": body, "done": False})
    return steps[:MAX_PLAN_STEPS]
