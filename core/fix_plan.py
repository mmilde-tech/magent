# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Structured issue ledger for fix turns (replaces ad-hoc nudges)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class FixIssue:
    id: str
    file: str
    symbol_or_lines: str
    problem: str
    fix: str
    status: str = "open"  # open | done | cannot


@dataclass
class FixPlanState:
    issues: list[FixIssue] = field(default_factory=list)

    def open_issues(self) -> list[FixIssue]:
        return [i for i in self.issues if i.status == "open"]

    def current(self) -> FixIssue | None:
        for item in self.issues:
            if item.status == "open":
                return item
        return None

    def all_resolved(self) -> bool:
        return bool(self.issues) and not self.open_issues()

    def focus_nudge(self) -> str | None:
        cur = self.current()
        if not cur:
            return None
        idx = self.issues.index(cur) + 1
        return (
            f"Fix plan: work issue {idx}/{len(self.issues)} only — "
            f"{cur.id} in {cur.file} ({cur.symbol_or_lines}): {cur.problem}. "
            f"Suggested fix: {cur.fix}"
        )


def parse_report_issues(raw: list[dict[str, Any]]) -> tuple[FixPlanState | None, str | None]:
    if not raw:
        return None, "issues list is empty"
    state = FixPlanState()
    for row in raw[:12]:
        iid = str(row.get("id", "") or "").strip()
        if not iid:
            return None, "each issue needs an id"
        state.issues.append(
            FixIssue(
                id=iid,
                file=str(row.get("file", "") or "").strip(),
                symbol_or_lines=str(row.get("symbol_or_lines", "") or "").strip(),
                problem=str(row.get("problem", "") or "").strip(),
                fix=str(row.get("fix", "") or "").strip(),
            )
        )
    return state, None


def mark_issue_done(state: FixPlanState | None, *, path: str, syntax_valid: bool) -> None:
    """Deprecated per-edit marking — use resolve_open_issues_on_turn_success at turn end."""
    return


def resolve_open_issues_on_turn_success(
    state: FixPlanState | None,
    *,
    syntax_gate: str,
    runtime_verify: str,
    touched_paths: set[str],
) -> None:
    """Mark fix-plan issues done only after a successful gated turn, not on first disk edit."""
    if state is None:
        return
    if syntax_gate != "passed":
        return
    if runtime_verify == "failed":
        return
    touched = {p.replace("\\", "/").lower() for p in touched_paths}
    for issue in list(state.open_issues()):
        norm_file = issue.file.replace("\\", "/").lower() if issue.file else ""
        if not norm_file or norm_file in touched:
            issue.status = "done"