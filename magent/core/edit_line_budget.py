# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Cap cumulative line churn per file per agent turn (stability for extend-existing work)."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from magent.security.diff_format import diff_line_stats
from magent.security.protected_paths import normalize_rel_path
from magent.security.workspace_guard import resolve_in_workspace
from magent.tools.edit_preview import build_edit_preview
from magent.tools.filesystem import _normalize_newlines


WRITE_BUDGET_TOOLS = frozenset(
    {"write_file", "edit_file", "apply_patch", "replace_lines", "replace_block"}
)


@dataclass(frozen=True)
class LineChangeEstimate:
    rel: str
    delta: int
    is_new_file: bool


def _line_delta(before: str, after: str) -> int:
    """Existing lines changed or removed.

    Added lines are free: the limit protects existing code from being rewritten, and a long
    insertion took the model minutes to write — rejecting it afterwards only burns them.
    """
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
    return diff_line_stats(diff)[1]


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

    if name == "replace_block":
        try:
            from magent.tools.block_resolve import resolve_block_span

            before = target.read_text(encoding="utf-8", errors="replace")
            span = resolve_block_span(before, rel, str(args.get("selector", "") or ""))
            if isinstance(span, str):
                return None
            return LineChangeEstimate(
                rel=rel,
                delta=_line_delta(
                    before.replace("\r\n", "\n"),
                    _after_replace_lines(
                        before,
                        span.start_line,
                        span.end_line,
                        str(args.get("new_content", "")),
                    )
                    or before,
                ),
                is_new_file=False,
            )
        except OSError:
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
    removed = int(preview.get("lines_removed") or 0)
    if removed > 20:
        from magent.core.block_edit import removed_lines_exist_elsewhere

        gone = {
            line[1:]
            for line in str(preview.get("diff") or "").splitlines()
            if line.startswith("-") and not line.startswith("---")
        }
        # Moving a block into its own file rewrites nothing: the code still exists.
        if removed_lines_exist_elsewhere(workspace, target, gone):
            removed = 0
    return LineChangeEstimate(rel=rel, delta=removed, is_new_file=False)


def edit_line_budget_warn_reason(
    budget: dict[str, int] | None,
    estimate: LineChangeEstimate,
    *,
    limit: int,
    threshold: float = 0.7,
) -> str | None:
    if budget is None or limit <= 0:
        return None
    if estimate.is_new_file or estimate.delta <= 0:
        return None
    norm = normalize_rel_path(estimate.rel) or estimate.rel.replace("\\", "/")
    used = budget.get(norm, 0) if budget else 0
    projected = used + estimate.delta
    soft_cap = int(limit * threshold)
    if projected < soft_cap or used >= soft_cap:
        return None
    return (
        f"Edit line budget warning: {norm!r} would reach ~{projected}/{limit} lines "
        "changed this turn (70% threshold). Prefer smaller hunks if you can."
    )


def edit_line_budget_block_reason(
    budget: dict[str, int] | None,
    estimate: LineChangeEstimate,
    *,
    limit: int,
    current_tool_step: int = 0,
    last_edit_step_by_path: dict[str, int] | None = None,
    soft_near_edit: bool = False,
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
    if soft_near_edit and last_edit_step_by_path:
        last = last_edit_step_by_path.get(norm)
        if last is not None and current_tool_step - last <= 3:
            return None
    return (
        f"Edit line budget: {norm!r} would rewrite ~{estimate.delta} existing lines "
        f"({used}/{limit} already used this turn). Nothing was changed. Do not resend the same "
        "code: edit only the lines that must differ with edit_file. To move or merge whole "
        "files use copy_file or inline_scripts. (Limit: MAGENT_MAX_EDIT_LINES_PER_FILE_PER_TURN.)"
    )


def record_line_change(budget: dict[str, int] | None, estimate: LineChangeEstimate) -> None:
    if budget is None or estimate.is_new_file or estimate.delta <= 0:
        return
    norm = normalize_rel_path(estimate.rel) or estimate.rel.replace("\\", "/")
    budget[norm] = budget.get(norm, 0) + estimate.delta