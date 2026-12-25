# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Attach post-edit excerpts and regression context to tool results."""

from __future__ import annotations

import difflib
from pathlib import Path

from magent.security.backups import BackupStore
from magent.security.protected_paths import normalize_rel_path

from magent import config


def _numbered_excerpt(lines: list[str], start: int, end: int, *, cap: int = 1500) -> str:
    start = max(1, start)
    end = min(len(lines), end)
    if start > end:
        return ""
    out: list[str] = []
    n = 0
    for i in range(start, end + 1):
        row = f"{i}: {lines[i - 1]}"
        if n + len(row) + 1 > cap:
            out.append("…")
            break
        out.append(row)
        n += len(row) + 1
    return "\n".join(out)


def _changed_line_span(before: str, after: str) -> tuple[int, int]:
    bl = before.splitlines()
    al = after.splitlines()
    matcher = difflib.SequenceMatcher(None, bl, al)
    first: int | None = None
    last: int | None = None
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if first is None:
            first = j1 + 1
        last = j2
    if first is None or last is None:
        return (1, min(1, len(al)))
    return (first, max(last, first))


def enrich_edit_result(
    workspace: Path,
    path: str,
    result: dict,
    *,
    backups: BackupStore | None = None,
    before_text: str | None = None,
) -> dict:
    """Add after_excerpt, new_total_lines, line_shift on successful edits."""
    if not result.get("success"):
        return result
    norm = normalize_rel_path(path) or path.replace("\\", "/")
    target = workspace / norm
    if not target.is_file():
        return result
    try:
        after = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return result
    before = before_text
    if before is None and backups is not None:
        rec = backups.latest_for(norm)
        if rec and rec.operation != "created_file" and rec.backup_file.is_file():
            try:
                before = rec.backup_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                before = None
    alines = after.splitlines()
    out = dict(result)
    out["new_total_lines"] = len(alines)
    if before is not None:
        blines = before.splitlines()
        out["line_shift"] = len(alines) - len(blines)
        c0, c1 = _changed_line_span(before, after)
        pad = 5
        excerpt = _numbered_excerpt(alines, max(1, c0 - pad), min(len(alines), c1 + pad))
        if excerpt:
            out["after_excerpt"] = excerpt
        if config.EDIT_NO_PROGRESS_ENABLED:
            from magent.core.edit_no_progress import is_no_progress_edit

            if is_no_progress_edit(before, after, norm):
                out["no_progress"] = True
                prior = out.get("warning") or ""
                out["warning"] = (
                    f"{prior} Edit made no meaningful code change (comments/whitespace only)."
                ).strip()
    return out


def revert_region_excerpt(
    workspace: Path,
    path: str,
    *,
    backups: BackupStore | None,
    before_text: str,
    after_text: str,
    pad: int = 6,
) -> str:
    """±pad lines around the attempted change (numbered, on attempted after-text)."""
    alines = after_text.splitlines()
    c0, c1 = _changed_line_span(before_text, after_text)
    return _numbered_excerpt(alines, max(1, c0 - pad), min(len(alines), c1 + pad), cap=2000)