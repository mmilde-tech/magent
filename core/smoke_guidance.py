# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Scoped guidance when browser smoke / vision QA reports issues — reduces fix hallucinations."""

from __future__ import annotations

from core.intent_signals import user_wants_smoke_driven_fixes


def smoke_fix_scope_guidance(user_text: str) -> str:
    """Rules injected before smoke retry nudges (gate + mid-turn run_web_smoke)."""
    lines = [
        "Smoke / browser QA reported issues. Follow these rules on this fix pass:",
        "• Fix ONLY what the failure messages name (selector, path, error text). "
        "Do not invent extra bugs.",
        "• read_file with line_numbers true on files you will edit; match disk exactly.",
        "• CSS: background-color transparent on headings/text is normal — the visible surface "
        "is the parent. Do not add body/html backgrounds unless a failure says to.",
        "• Headings: use color: var(--text-primary) (or inherit), not hardcoded #000/#fff, "
        "so light/dark both pass contrast.",
        "• Do not change h1, theme, or global colors unless the failure list or user message "
        "names that selector or task.",
        "• If a failure seems wrong, read the file and fix the user’s original task first; "
        "say so in chat instead of speculative rewrites.",
    ]
    if not user_wants_smoke_driven_fixes(user_text):
        lines.append(
            "• User did not ask for contrast/QA/theme — minimal surgical fix for listed "
            "failures only; no unrelated polish."
        )
    return "\n".join(lines)


def smoke_midturn_guidance(user_text: str, *, contrast_in_report: bool) -> str:
    """Short push_guidance when run_web_smoke fails inside a turn."""
    base = smoke_fix_scope_guidance(user_text)
    if contrast_in_report:
        base += (
            "\n• Contrast failures list fg/bg and ratio — adjust those selectors only; "
            "do not guess transparency or heading problems not in the tool JSON."
        )
    return base