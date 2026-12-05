# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Heuristic lint for CSS that breaks range/checkbox form controls (blast-radius rules)."""

from __future__ import annotations

import re

_RANGE_SELECTOR = re.compile(r"""input\s*\[\s*type\s*=\s*["']?range["']?\s*\]""", re.I)
_DESCENDANT_RANGE = re.compile(
    r"""(?:^|[\s,])(?:[.#][\w-]+|[\w-]+)[\s\w,.#:\[\]="'-]*\s+input\s*\[\s*type\s*=\s*["']?range""",
    re.I,
)
_CHILD_RANGE = re.compile(r""">\s*input\s*\[\s*type\s*=\s*["']?range""", re.I)


def _strip_css_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _iter_rule_blocks(css: str) -> list[tuple[str, str]]:
    cleaned = _strip_css_comments(css)
    blocks: list[tuple[str, str]] = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", cleaned, re.S):
        sel = m.group(1).strip()
        body = m.group(2).strip()
        if sel and body:
            blocks.append((sel, body))
    return blocks


def lint_css_form_controls(css: str, path: str = "styles.css") -> list[str]:
    """Return human-readable warnings (syntax gate / web coherence, not hard block)."""
    issues: list[str] = []
    for selector, body in _iter_rule_blocks(css):
        if not _RANGE_SELECTOR.search(selector):
            continue
        sel_short = " ".join(selector.split())[:72]
        if re.search(r"\bpadding\s*:", body, re.I):
            if not re.search(r"\bpadding\s*:\s*0(?:\s|;|px)", body, re.I):
                issues.append(
                    f"{path}: padding on range slider ({sel_short}…) breaks thumb dragging — "
                    "use padding:0 on input[type=range]; style the track with ::-webkit-slider-runnable-track."
                )
        if re.search(r"\bborder\s*:\s*(?!none)", body, re.I) and re.search(
            r"\bborder\s*:\s*[^;]*\d", body, re.I
        ):
            issues.append(
                f"{path}: border on range slider ({sel_short}…) can block interaction — "
                "prefer border:none on the input; style the thumb only."
            )
        if re.search(r"\bwidth\s*:\s*100%", body, re.I):
            if _DESCENDANT_RANGE.search(selector) and not _CHILD_RANGE.search(selector):
                issues.append(
                    f"{path}: width:100% on range under descendant selector ({sel_short}…) — "
                    "often breaks flex rows; scope with #angle or .row > input[type=range]."
                )
        if _DESCENDANT_RANGE.search(selector) and not _CHILD_RANGE.search(selector):
            if re.search(r"(?:\.control-group|\.form|\.panel|main|\.container)\b", selector, re.I):
                issues.append(
                    f"{path}: broad descendant range rule ({sel_short}…) also hits nested "
                    "sliders — split #angle vs .color-stop-item .stop-slider / .opacity-slider."
                )
    return issues[:8]