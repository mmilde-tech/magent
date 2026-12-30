# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Require read_file before edit_file/write_file on existing paths (per turn)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from magent.core.file_digest import file_content_digest, record_path_read_digest
from magent.security.protected_paths import normalize_rel_path, workspace_relative_path

READ_TOOLS = frozenset({"read_file", "read_block"})
WRITE_TOOLS = frozenset(
    {"write_file", "edit_file", "apply_patch", "replace_lines", "replace_block"}
)

_STALE_DISK_MSG = "changed on disk after your read_file"


def _read_scope_key(rel_path: str) -> str:
    norm = normalize_rel_path(rel_path)
    return norm.lower() if norm else ""


def record_path_read(paths_read: set[str], rel_path: str) -> None:
    norm = normalize_rel_path(rel_path)
    if norm:
        paths_read.add(norm)
        paths_read.add(norm.lower())


def record_path_read_window(
    windows: dict[str, tuple[int, int]],
    rel_path: str,
    start_line: int,
    end_line: int,
) -> None:
    """Remember the last read_file line range for apply_patch disambiguation (1-based inclusive)."""
    key = _read_scope_key(rel_path)
    if not key:
        return
    s = max(1, int(start_line))
    e = max(s, int(end_line))
    windows[key] = (s, e)


def path_read_window(
    windows: dict[str, tuple[int, int]], rel_path: str
) -> tuple[int, int] | None:
    key = _read_scope_key(rel_path)
    if not key:
        return None
    return windows.get(key)


def path_was_read(rel_path: str, paths_read: set[str]) -> bool:
    norm = normalize_rel_path(rel_path)
    if not norm:
        return False
    low = {p.lower() for p in paths_read}
    return norm in paths_read or norm.lower() in low


def read_stale_block_reason(
    workspace: Path,
    rel_path: str,
    path_digests: dict[str, str] | None,
) -> str | None:
    """Block edits when the file bytes changed since the last read_file this turn."""
    if not path_digests:
        return None
    norm = normalize_rel_path(rel_path)
    if not norm:
        return None
    key = norm.lower()
    prior = path_digests.get(key)
    if not prior:
        return None
    current = file_content_digest(workspace / norm)
    if current and current != prior:
        return (
            f"{norm!r} changed on disk after your read_file. "
            "read_file it again, then edit_file."
        )
    return None


def read_before_edit_block_reason(
    workspace: Path,
    rel_path: str,
    paths_read: set[str],
    *,
    tool: str,
    allow_create_without_read: bool,
    path_digests: dict[str, str] | None = None,
) -> str | None:
    """None if the write may proceed; else error text for the tool result."""
    try:
        norm = workspace_relative_path(workspace, rel_path)
    except Exception:
        norm = normalize_rel_path(rel_path)
    if not norm:
        return f"Invalid path for {tool}."
    target = workspace.resolve() / norm
    if tool == "write_file" and allow_create_without_read and not target.is_file():
        return None
    if not target.is_file() and tool == "edit_file":
        return None
    stale = read_stale_block_reason(workspace, norm, path_digests)
    if stale:
        return stale
    if path_was_read(norm, paths_read):
        return None
    scope = "this session"
    if tool == "write_file":
        then = "read_file the file, then write_file it again (or edit_file only the part that changes)."
    else:
        then = "read_file the file (or the lines you will change), then retry with an exact old_string."
    return f"read_file required before {tool} on {norm!r} ({scope}). {then}"


def wrote_whole_file(args: dict, result: dict) -> bool:
    """True when write_file put the full content the model sent (not an append or a cut-off write)."""
    return bool(
        result.get("success")
        and not args.get("append")
        and not result.get("incomplete")
        and isinstance(args.get("content"), str)
    )


def read_before_edit_gate_issues(
    workspace: Path,
    touched_paths: set[str],
    paths_read: set[str],
) -> list[str]:
    """Paths written this turn without a prior read_file in the same turn."""
    issues: list[str] = []
    for rel in sorted(touched_paths):
        norm = normalize_rel_path(rel)
        if not norm:
            continue
        if not (workspace / norm).is_file():
            continue
        if path_was_read(norm, paths_read):
            continue
        issues.append(f"{norm}: edited without read_file in this turn")
    return issues


@dataclass
class ReadBeforeEditGateReport:
    passed: bool
    issues: list[str] = field(default_factory=list)

    def activity_lines(self) -> list[str]:
        if self.passed:
            return ["Read-before-edit: passed (each edited file was read_file'd this turn)"]
        lines = ["Read-before-edit: FAIL"]
        for item in self.issues[:8]:
            lines.append(f"  • {item}")
        return lines


def is_stale_read_block_reason(block_reason: str | None) -> bool:
    """True when the block is because file bytes changed since read_file (not merely unread)."""
    if not block_reason:
        return False
    return _STALE_DISK_MSG in block_reason


def read_before_edit_auto_satisfy_allowed(tool: str, block_reason: str | None) -> bool:
    """Only auto-register a read for never-read blocks on edit_file (exact match is safe)."""
    if not block_reason or is_stale_read_block_reason(block_reason):
        return False
    return tool == "edit_file"


def auto_satisfy_read_before_edit(
    workspace: Path,
    rel_path: str,
    paths_read: set[str],
    path_digests: dict[str, str] | None,
) -> None:
    """Register this path as read from current disk (harness — no extra model step)."""
    try:
        norm = workspace_relative_path(workspace, rel_path)
    except Exception:
        norm = normalize_rel_path(rel_path)
    if not norm:
        return
    target = workspace.resolve() / norm
    if not target.is_file():
        return
    record_path_read(paths_read, norm)
    if path_digests is not None:
        record_path_read_digest(path_digests, workspace, norm)


def read_before_edit_nudge(issues: list[str]) -> str:
    parts = [
        "Read-before-edit gate: every edited file must be read_file'd this turn before write/edit.",
        "",
    ]
    for item in issues:
        parts.append(f"• {item}")
    parts.append("")
    parts.append("read_file(path) → copy a short unique span → edit_file with that old_string.")
    return "\n".join(parts)