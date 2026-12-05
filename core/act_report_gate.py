# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Light gate: ACT turns with disk edits should include a short closure template."""

from __future__ import annotations

import re

_SECTION_HINTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("root cause", re.compile(r"\broot\s+cause\b", re.I)),
    (
        "what changed",
        re.compile(
            r"\b(what\s+changed|files?\s+changed|changes?\s+(made|applied))\b",
            re.I,
        ),
    ),
    (
        "how verified",
        re.compile(
            r"\b(how\s+(i\s+)?verified|verification|verified\s+with|tests?\s+pass)",
            re.I,
        ),
    ),
    (
        "not verified",
        re.compile(
            r"\b(not\s+verified|unverified|risks?|did\s+not\s+verify|could\s+not\s+verify)\b",
            re.I,
        ),
    ),
)


def missing_act_report_sections(text: str) -> list[str]:
    if not (text or "").strip():
        return [label for label, _ in _SECTION_HINTS]
    missing: list[str] = []
    for label, pattern in _SECTION_HINTS:
        if not pattern.search(text):
            missing.append(label)
    return missing


def act_report_nudge(missing: list[str]) -> str:
    need = ", ".join(missing[:4])
    return (
        "Before finishing, update your reply to include: "
        "Root cause · What changed (files) · How I verified (commands + pass/fail) · "
        "Not verified / risks. "
        f"Still missing cues for: {need}."
    )