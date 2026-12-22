# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Run a predetermined project check in EDIT mode (not freeform shell)."""

from __future__ import annotations

from pathlib import Path

from magent.config import PermissionMode
from magent.core.project_test_runner import (
    build_edit_check_command,
    outcome_to_tool_dict,
    run_argv_command,
)
from magent.security.permissions import can_write
from magent.security.workspace_guard import resolve_in_workspace


def _pick_kind(workspace: Path, kind: str, path: str) -> str:
    """Keep a kind that fits; otherwise choose the project-wide check."""
    if kind.strip().lower() not in ("", "auto"):
        return kind
    if Path(path.strip()).suffix.lower() in (".ts", ".tsx"):
        return "tsc"
    if path.strip():
        return ""  # one other file: syntax only, never run it unasked
    return "project_tests" if build_edit_check_command(workspace, kind="project_tests") else "tsc"


def tool_run_check(
    workspace: Path,
    kind: str,
    path: str = "",
    permission: PermissionMode = PermissionMode.EDIT,
    timeout_sec: int = 180,
) -> dict:
    if not can_write(permission):
        return {
            "success": False,
            "error": "run_check requires EDIT or FULL ACCESS (/permissions).",
        }
    if path.strip():
        try:
            resolve_in_workspace(workspace, path)
        except PermissionError as e:
            return {"success": False, "error": str(e)}
    built = build_edit_check_command(workspace, kind=_pick_kind(workspace, kind, path), path=path)
    if not built:
        if path.strip():
            # Nothing to run for this file type (HTML, CSS, TS without tsc, ...): check its syntax.
            from magent.tools.verification import tool_validate_syntax

            return {**tool_validate_syntax(workspace, path), "runner": "validate_syntax"}
        return {
            "success": False,
            "skipped": True,
            "error": "This project has no tests or type check to run. Pass path to check one file.",
        }
    argv, runner = built
    out = run_argv_command(workspace, argv, runner=runner, timeout_sec=timeout_sec)
    return outcome_to_tool_dict(out)


def run_check_command_label(workspace: Path, kind: str, path: str = "") -> str:
    built = build_edit_check_command(workspace, kind=kind, path=path)
    if not built:
        return f"run_check {kind} {path}".strip()
    argv, _ = built
    return " ".join(argv)