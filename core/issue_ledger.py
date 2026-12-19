# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Issues of the current task, saved in the project so a later pass or session can go on.

File: <workspace>/.local-agent/issues.json
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path

from core.fix_plan import FixIssue, FixPlanState

LEDGER_REL = ".local-agent/issues.json"
RESUME_TAG = "[mAgent resume]"
FIXED_LINE_HINT = "End your final reply with a line listing the issue ids you fixed, e.g. `Fixed: 1, 3`."

# The message must be about going on, not just contain the word ("the animation should continue").
_RESUME = re.compile(
    r"^\W*(?:(?:ok|okay|yes|please|now|great|good|perfect)\b\W*)*"
    r"(?:continue|resume|go on|keep going|carry on|proceed|pick up where)\b",
    re.I,
)
_FIXED = re.compile(r"^\W*fixed\W*:\W*(.+)$", re.I | re.M)


@dataclass
class TaskLedger:
    task: str = ""
    issues: list[FixIssue] = field(default_factory=list)
    handoff: str = ""
    files: list[str] = field(default_factory=list)
    finished: bool = False
    updated: str = ""

    def open_issues(self) -> list[FixIssue]:
        return [i for i in self.issues if i.status == "open"]

    def unfinished(self) -> bool:
        return bool(self.open_issues()) or not self.finished


def user_wants_resume(text: str) -> bool:
    return bool(_RESUME.match(text or ""))


def load_ledger(workspace: Path) -> TaskLedger | None:
    try:
        raw = json.loads((workspace / LEDGER_REL).read_text(encoding="utf-8"))
        known = {f.name for f in fields(FixIssue)}
        issues = [FixIssue(**{k: v for k, v in row.items() if k in known}) for row in raw["issues"]]
        return TaskLedger(
            task=str(raw["task"]),
            issues=issues,
            handoff=str(raw.get("handoff", "")),
            files=[str(p) for p in raw.get("files", [])],
            finished=bool(raw.get("finished")),
            updated=str(raw.get("updated", "")),
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def save_ledger(workspace: Path, ledger: TaskLedger) -> None:
    ledger.updated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    path = workspace / LEDGER_REL
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(ledger), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass  # losing the hand-off must not fail the turn


def resumable(workspace: Path, user_text: str) -> TaskLedger | None:
    """The saved task when the user asks to go on and something is left."""
    if not user_wants_resume(user_text):
        return None
    ledger = load_ledger(workspace)
    return ledger if ledger and ledger.unfinished() else None


def parse_fixed_ids(text: str) -> set[str] | None:
    """Ids from a `Fixed: 1, 3` line; None when there is no such line, empty for `Fixed: none`."""
    rows = _FIXED.findall(text or "")
    if not rows:
        return None
    ids = {w.strip("`*#.()[] ") for w in re.split(r"[,;\s]+|\band\b", rows[-1])}
    return {i for i in ids if i and i.lower() != "none"}


def close_issues(
    plan: FixPlanState | None,
    *,
    finished: bool,
    edited: bool,
    touched: set[str],
    fixed_ids: set[str] | None,
) -> int:
    """Close what the pass worked on. Without a passing check the status is 'unverified'."""
    closed = 0
    if plan is None:
        return 0
    touched_l = {p.replace("\\", "/").lower() for p in touched}
    only_one = len(plan.issues) == 1
    for issue in plan.open_issues():
        if fixed_ids is not None:
            hit = issue.id in fixed_ids
        else:
            # No list from the model: believe a finished pass only for files it changed.
            where = issue.file.replace("\\", "/").lower()
            hit = finished and edited and (only_one or not where or where in touched_l)
        if hit:
            issue.status = "unverified"
            closed += 1
    return closed


def resume_suffix(ledger: TaskLedger) -> str:
    """Everything a pass with an empty context needs to go straight to the next fix."""
    current = next(iter(ledger.open_issues()), None)
    lines = [f"\n\n---\n{RESUME_TAG} Go on with this saved task. Do not explore the project again."]
    lines.append(f"Task: {ledger.task.strip()[:2500]}")
    closed = [i for i in ledger.issues if i.status != "open"]
    if closed:
        lines.append("Already handled: " + "; ".join(f"{i.id} ({i.status}) {i.problem[:90]}" for i in closed))
    if current:
        where = " ".join(x for x in (current.file, current.symbol_or_lines) if x) or "place not known yet"
        lines.append(f"Work on this issue only: {current.id} — {where}: {current.problem}")
        if current.root_cause:
            lines.append(f"Root cause: {current.root_cause}")
        if current.fix:
            lines.append(f"Planned fix: {current.fix}")
        waiting = [i.id for i in ledger.open_issues()[1:]]
        if waiting:
            lines.append(f"Later, not now: {', '.join(waiting)}")
    if ledger.files:
        lines.append("Files changed so far: " + ", ".join(ledger.files[-12:]))
    if ledger.handoff:
        lines.append(f"Notes from the last pass:\n{ledger.handoff[:1800]}")
    lines.append("Read only the function involved, edit, check it, then finish.")
    if ledger.issues:
        lines.append(FIXED_LINE_HINT)
    return "\n".join(lines)
