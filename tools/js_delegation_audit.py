# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Heuristics for common broken event-delegation patterns in JS (general, not project-specific)."""

from __future__ import annotations

import re
from pathlib import Path

# Reads data-* index/id from event.target while inputs live inside a parent row.
_TARGET_DATA_ATTR = re.compile(
    r"""(?ix)
    (?:event\.target|target)
    \s*\.\s*getAttribute\s*\(\s*['"]data-(?:index|id|idx)['"]\s*\)
    """
)

_DELEGATION_CONTAINER_CUES = re.compile(
    r"(?i)addEventListener\s*\(\s*['\"](?:input|change)['\"]",
)


def delegation_data_attr_warnings(js_source: str, *, rel_path: str = "") -> list[str]:
    """
    Warn when delegated handlers likely read row keys from the wrong node.

    Typical bug: data-index on `.item` parent but handler uses event.target (the input).
    """
    if not js_source or not _DELEGATION_CONTAINER_CUES.search(js_source):
        return []
    if not _TARGET_DATA_ATTR.search(js_source):
        return []
    label = rel_path or "script"
    return [
        f"{label}: delegated input/change handler reads data-index (or data-id) from "
        "event.target — use event.target.closest('.row-class') (or the parent that "
        "carries data-index), then read the attribute from that element."
    ]


def audit_touched_js_delegation(workspace: Path, touched_paths: set[str] | list[str]) -> list[str]:
    out: list[str] = []
    for rel in touched_paths:
        r = rel.replace("\\", "/")
        if not r.lower().endswith((".js", ".mjs", ".cjs")):
            continue
        path = workspace / r
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        out.extend(delegation_data_attr_warnings(text, rel_path=r))
    return out