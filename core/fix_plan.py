# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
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
    root_cause: str = ""
    references_checked: list[str] = field(default_factory=list)
    status: str = "open"  # open | done | unverified | cannot


@dataclass
class FixPlanState:
    issues: list[FixIssue] = field(default_factory=list)

    def __str__(self) -> str:
        """Plain text for UIs (Desktop shows this in the chat)."""
        marks = {"done": "✓", "unverified": "~", "cannot": "?"}
        return "Fix plan: " + " · ".join(
            f"{marks.get(i.status, '○')} {i.file or 'project'} — {i.problem}" for i in self.issues
        )

    def open_issues(self) -> list[FixIssue]:
        return [i for i in self.issues if i.status == "open"]

    def current(self) -> FixIssue | None:
        for item in self.issues:
            if item.status == "open":
                return item
        return None

    def all_resolved(self) -> bool:
        return bool(self.issues) and not self.open_issues()

    def sidebar_lines(self) -> list[str]:
        lines: list[str] = []
        for item in self.issues:
            if item.status == "done":
                mark = "[green]✓[/]"
            elif item.status == "unverified":
                mark = "[yellow]~[/]"
            elif item.status == "cannot":
                mark = "[yellow]?[/]"
            else:
                mark = "[dim]○[/]"
            where = item.file or "(no file)"
            lines.append(f"{mark} {item.id} — {where}")
        return lines

    def focus_nudge(self) -> str | None:
        cur = self.current()
        if not cur:
            return None
        idx = self.issues.index(cur) + 1
        bits = [
            f"Fix plan: work issue {idx}/{len(self.issues)} only — "
            f"{cur.id} in {cur.file} ({cur.symbol_or_lines}): {cur.problem}.",
            f"Suggested fix: {cur.fix}",
        ]
        if cur.root_cause:
            bits.append(f"Root cause: {cur.root_cause}")
        if cur.references_checked:
            bits.append(
                "References checked: " + ", ".join(cur.references_checked[:6]),
            )
        return " ".join(bits)


def fix_plan_sidebar_markup(state: FixPlanState | None) -> str:
    if state is None or not state.issues:
        return ""
    body = "[bold]Fix plan[/]\n" + "\n".join(state.sidebar_lines())
    return body


def _paths_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        if isinstance(item, str) and item.strip():
            out.append(item.strip().replace("\\", "/"))
    return out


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
                root_cause=str(row.get("root_cause", "") or "").strip(),
                references_checked=_paths_list(row.get("references_checked")),
            )
        )
    return state, None


def mark_issue_done(state: FixPlanState | None, *, path: str, syntax_valid: bool) -> None:
    """Deprecated per-edit marking — use resolve_open_issues_on_turn_success at turn end."""
    return


def _turn_has_verification(
    *,
    runtime_verify: str,
    project_tests: str,
    verify_hooks: str,
    run_check_passed: bool,
) -> bool:
    if project_tests == "passed":
        return True
    if run_check_passed:
        return True
    if runtime_verify == "passed":
        return True
    if verify_hooks == "passed":
        return True
    return False


def resolve_open_issues_on_turn_success(
    state: FixPlanState | None,
    *,
    syntax_gate: str,
    runtime_verify: str,
    touched_paths: set[str],
    project_tests: str = "skipped",
    verify_hooks: str = "skipped",
    run_check_passed: bool = False,
    fixed_ids: set[str] | None = None,
) -> None:
    """Mark fix-plan issues done only after verification passed — not syntax alone."""
    if state is None:
        return
    if syntax_gate != "passed":
        return
    if runtime_verify == "failed":
        return
    if not _turn_has_verification(
        runtime_verify=runtime_verify,
        project_tests=project_tests,
        verify_hooks=verify_hooks,
        run_check_passed=run_check_passed,
    ):
        return
    touched = {p.replace("\\", "/").lower() for p in touched_paths}
    for issue in list(state.open_issues()):
        if fixed_ids is not None:
            # The model listed what it fixed; the rest stays open even in a touched file.
            if issue.id in fixed_ids:
                issue.status = "done"
            continue
        norm_file = issue.file.replace("\\", "/").lower() if issue.file else ""
        if not norm_file:
            continue
        if norm_file in touched:
            issue.status = "done"