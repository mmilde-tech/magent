# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Turn trust: gate status, disk vs chat paths, completion summary for the UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from magent.config import PermissionMode
from magent.core.turn_integrity import assistant_cites_backup_snapshot, paths_mentioned

_GATE_PASSED = "passed"
_GATE_SKIPPED = "skipped"
_GATE_FAILED = "failed"


@dataclass
class DeliveryGateReport:
    passed: bool
    issues: list[str] = field(default_factory=list)

    def activity_lines(self) -> list[str]:
        if self.passed:
            return ["Delivery gate: passed (named paths touched, file bytes changed)"]
        lines = ["Delivery gate: FAIL"]
        for item in self.issues[:8]:
            lines.append(f"  • {item}")
        return lines


@dataclass
class TurnTrustReport:
    """Per-turn gate outcomes shown at completion (no component presets)."""

    syntax: str = _GATE_SKIPPED
    delivery: str = _GATE_SKIPPED
    read_before_edit: str = _GATE_SKIPPED
    web_smoke: str = _GATE_SKIPPED
    runtime_verify: str = _GATE_SKIPPED
    browser_proof: str = _GATE_SKIPPED
    verify: str = _GATE_SKIPPED
    project_tests: str = _GATE_SKIPPED

    def as_completion_lines(self) -> list[str]:
        return [
            f"Syntax: {self.syntax}",
            f"Delivery: {self.delivery}",
            f"Read-before-edit: {self.read_before_edit}",
            f"Web smoke: {self.web_smoke}",
            f"Runtime verify: {self.runtime_verify}",
            f"Browser proof: {self.browser_proof}",
            f"Verify hooks: {self.verify}",
            f"Project tests: {self.project_tests}",
        ]

    def gate_rows(self) -> list[tuple[str, str]]:
        return [
            ("Syntax", self.syntax),
            ("Delivery", self.delivery),
            ("Read-before-edit", self.read_before_edit),
            ("Web smoke", self.web_smoke),
            ("Runtime verify", self.runtime_verify),
            ("Browser proof", self.browser_proof),
            ("Verify hooks", self.verify),
            ("Project tests", self.project_tests),
        ]


def mode_completion_footer(
    *,
    ask_mode: bool,
    planning_mode: bool,
    permission: PermissionMode,
    edited_this_turn: bool,
) -> str | None:
    """Cursor-style hint when the user is in a non-editing mode (shown after the reply)."""
    if edited_this_turn:
        return None
    if ask_mode:
        return (
            "_You're in **Ask** mode — I can read and explain, but I can't change files. "
            "Switch the mode dropdown to **Agent** and set permission to **Edit** to apply changes._"
        )
    if planning_mode:
        return (
            "_You're in **Plan** mode — I can only outline next steps. "
            "Switch to **Agent** (or send `/act`) to run tools and edit files._"
        )
    if permission == PermissionMode.READ_ONLY:
        return (
            "_**Read only** is enabled — nothing was written this turn. "
            "Change permission to **Edit** (or `/permissions edit`) to implement suggestions._"
        )
    return None


def assistant_disk_path_crosscheck(
    assistant_text: str,
    touched_paths: set[str],
    workspace: Path,
    *,
    explore_read_turn: bool = False,
) -> str | None:
    """Warn when the model's summary paths do not match this turn's disk edits."""
    touched = {p.replace("\\", "/") for p in touched_paths if p}
    if assistant_cites_backup_snapshot(assistant_text):
        disk = ", ".join(sorted(touched)) if touched else "(none)"
        return (
            "Note (mAgent): the summary cited mAgent's backups/… store, not the live workspace. "
            f"Files actually updated this turn: {disk}."
        )

    claimed = {p.replace("\\", "/") for p in paths_mentioned(assistant_text, workspace=workspace)}
    claimed = {p for p in claimed if not p.lower().startswith("backups/")}

    if not touched and claimed:
        if explore_read_turn:
            return None
        return (
            "Note (mAgent): the summary mentioned "
            f"{', '.join(sorted(claimed))}, but no write_file/edit_file succeeded this turn."
        )
    if not claimed or not touched:
        return None

    claimed_files = {p for p in claimed if (workspace / p).is_file() or "/" in p}
    only_chat = sorted(claimed_files - touched)
    if only_chat:
        return (
            "Note (mAgent): the summary mentioned "
            f"{', '.join(only_chat)}, but this turn only updated "
            f"{', '.join(sorted(touched))} on disk."
        )
    if claimed_files and touched and not claimed_files.intersection(touched):
        return (
            "Note (mAgent): the summary cited "
            f"{', '.join(sorted(claimed_files))}; disk updates were "
            f"{', '.join(sorted(touched))}."
        )
    return None


def assistant_text_after_disk_edits(
    final_text: str,
    turn_trust: TurnTrustReport,
    *,
    last_reply_detail: str = "empty",
) -> str:
    """Honest wrap-up when files changed — smoke failure must not read as 'all verified'."""
    if final_text.strip():
        body = final_text.rstrip()
    else:
        body = (
            "Task finished — files were updated on disk. "
            f"The model's last reply was {last_reply_detail}; see edit diffs above."
        )
    if turn_trust.web_smoke == "failed":
        body += (
            "\n\nNote (mAgent): browser smoke still reports issues (see run_web_smoke above). "
            "Fix the selectors smoke listed (often light-mode contrast on buttons/controls). "
            "Try: fix light theme toggle contrast — or /smoke."
        )
    elif turn_trust.web_smoke == "passed":
        body += "\n\nBrowser smoke passed (load, toggle, and contrast checks)."
    elif turn_trust.web_smoke == "skipped":
        pass
    return body


def format_turn_completion_block(
    modified_paths: list[str],
    trust: TurnTrustReport,
    *,
    path_crosscheck: str | None = None,
    explore_read_turn: bool = False,
    mode_footer: str | None = None,
    fuzzy_edits: list[dict[str, str]] | None = None,
) -> str:
    marker = {"passed": "✓", "failed": "✗", "skipped": "—"}

    lines = ["#### Turn complete", ""]
    if modified_paths:
        paths_fmt = ", ".join(f"`{p}`" for p in modified_paths)
        lines.append(f"**Files updated:** {paths_fmt}")
    elif explore_read_turn:
        lines.append("**Files updated:** _(none — read/explore turn)_")
    else:
        lines.append(
            "**Files updated:** _(none — read-only or no successful edits)_"
        )
    fuzzy = fuzzy_edits or []
    if fuzzy:
        lines.extend(["", "**Edits to double-check** (non-exact match):", ""])
        for row in fuzzy[:12]:
            p = row.get("path") or "?"
            mode = row.get("match_mode") or "non-exact"
            lines.append(f"- `{p}` — {mode}")
    lines.extend(["", "**Trust gates**", ""])
    for label, status in trust.gate_rows():
        sym = marker.get(status, "·")
        lines.append(f"- {sym} **{label}:** {status}")
    if path_crosscheck:
        lines.extend(["", f"> {path_crosscheck}"])
    if mode_footer:
        lines.extend(["", "---", "", mode_footer])
    return "\n".join(lines)