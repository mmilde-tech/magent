# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Run project tests using the project's native runner and interpreter."""

from __future__ import annotations

from pathlib import Path

from magent.config import PermissionMode
from magent.core.project_test_runner import detect_test_runner, outcome_to_tool_dict, run_detected_tests
from magent.security.permissions import can_write
from magent.security.workspace_guard import resolve_in_workspace


def tool_run_tests(
    workspace: Path,
    path: str = ".",
    permission: PermissionMode = PermissionMode.EDIT,
    timeout_sec: int = 180,
    filter: str | None = None,
) -> dict:
    if not can_write(permission):
        return {
            "success": False,
            "error": "run_tests requires EDIT or FULL ACCESS (/permissions).",
        }
    try:
        root = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return {"success": False, "error": str(e)}
    if path.strip() and path.strip() != "." and not root.is_dir() and not root.is_file():
        return {"success": False, "error": "path must exist under the workspace."}
    if detect_test_runner(workspace) is None:
        return {
            "success": False,
            "skipped": True,
            "error": "No test runner detected (pytest, npm test, go test, or cargo test).",
        }
    rel = str(root.relative_to(workspace.resolve())).replace("\\", "/")
    if root.is_file():
        rel = str(root.relative_to(workspace.resolve())).replace("\\", "/")
    out = run_detected_tests(
        workspace,
        path=rel if path.strip() and path.strip() != "." else ".",
        test_filter=filter,
        timeout_sec=timeout_sec,
    )
    return outcome_to_tool_dict(out)