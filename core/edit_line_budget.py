# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Cap cumulative line churn per file per agent turn (stability for extend-existing work)."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from security.diff_format import diff_line_stats
from security.protected_paths import normalize_rel_path
from security.workspace_guard import resolve_in_workspace
from tools.edit_preview import build_edit_preview
from tools.filesystem import _normalize_newlines


WRITE_BUDGET_TOOLS = frozenset(
    {"write_file", "edit_file", "apply_patch", "replace_lines"}
)


@dataclass(frozen=True)
class LineChangeEstimate:
    rel: str
    delta: int
    is_new_file: bool


def _line_delta(before: str, after: str) -> int:
    if before == after:
        return 0
    diff = "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            n=0,
        )
    )
    if not diff:
        return 0
    added, removed = diff_line_stats(diff)
    return added + removed


def _after_replace_lines(before: str, start_line: int, end_line: int, content: str) -> str | None:
    text = _normalize_newlines(before)
    lines = text.splitlines()
    if not lines and not text:
        lines = []
    s = max(1, int(start_line))
    e = int(end_line)
    if e < s:
        return None
    if s > len(lines):
        return None
    e = min(e, len(lines))
    new_lines = _normalize_newlines(content).splitlines()
    updated_lines = lines[: s - 1] + new_lines + lines[e:]
    updated = "\n".join(updated_lines)
    if before.endswith("\n"):
        updated += "\n"
    return updated


def estimate_tool_line_change(
    workspace: Path, name: str, args: dict[str, Any]
) -> LineChangeEstimate | None:
    """Dry-run line delta for a write tool. None = cannot estimate (let tool run)."""
    if name not in WRITE_BUDGET_TOOLS:
        return None
    rel = normalize_rel_path(str(args.get("path", "") or ""))
    if not rel:
        return None
    try:
        target = resolve_in_workspace(workspace, rel)
    except PermissionError:
        return None
    is_new = not target.is_file()
    if is_new and name == "write_file":
        return LineChangeEstimate(rel=rel, delta=0, is_new_file=True)
    if is_new:
        return None

    if name == "replace_lines":
        try:
            before = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        after = _after_replace_lines(
            before,
            int(args.get("start_line", 1)),
            int(args.get("end_line", 1)),
            str(args.get("content", "")),
        )
        if after is None:
            return None
        return LineChangeEstimate(
            rel=rel, delta=_line_delta(before.replace("\r\n", "\n"), after), is_new_file=False
        )

    preview = build_edit_preview(workspace, name, args)
    if not preview.get("success"):
        return None
    added = int(preview.get("lines_added") or 0)
    removed = int(preview.get("lines_removed") or 0)
    return LineChangeEstimate(rel=rel, delta=added + removed, is_new_file=False)


def edit_line_budget_block_reason(
    budget: dict[str, int] | None,
    estimate: LineChangeEstimate,
    *,
    limit: int,
) -> str | None:
    if budget is None or limit <= 0:
        return None
    if estimate.is_new_file:
        return None
    if estimate.delta <= 0:
        return None
    key = estimate.rel.replace("\\", "/")
    norm = normalize_rel_path(key) or key
    used = budget.get(norm, 0) if budget else 0
    if used + estimate.delta <= limit:
        return None
    return (
        f"Edit line budget: {norm!r} would change ~{estimate.delta} lines this step "
        f"({used}/{limit} already used this turn). "
        "Split into smaller apply_patch or edit_file hunks, use replace_lines on one "
        "section, validate_syntax, then continue in a follow-up message — or user runs "
        "/undo and retries. Set MAGENT_MAX_EDIT_LINES_PER_FILE_PER_TURN=0 to disable."
    )


def record_line_change(budget: dict[str, int] | None, estimate: LineChangeEstimate) -> None:
    if budget is None or estimate.is_new_file or estimate.delta <= 0:
        return
    norm = normalize_rel_path(estimate.rel) or estimate.rel.replace("\\", "/")
    budget[norm] = budget.get(norm, 0) + estimate.delta