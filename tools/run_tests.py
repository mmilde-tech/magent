# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Run project tests safely (pytest / unittest discovery only)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from config import PermissionMode
from security.permissions import can_run_shell
from security.workspace_guard import resolve_in_workspace

MAX_TEST_OUTPUT = 24_000
DEFAULT_TIMEOUT = 180


def _has_pytest_project(workspace: Path) -> bool:
    if (workspace / "pytest.ini").is_file():
        return True
    if (workspace / "pyproject.toml").is_file():
        try:
            text = (workspace / "pyproject.toml").read_text(encoding="utf-8")
        except OSError:
            text = ""
        if "[tool.pytest" in text:
            return True
    return (workspace / "tests").is_dir() or (workspace / "test").is_dir()


def tool_run_tests(
    workspace: Path,
    path: str = ".",
    permission: PermissionMode = PermissionMode.EDIT,
    timeout_sec: int = DEFAULT_TIMEOUT,
) -> dict:
    if not can_run_shell(permission):
        return {
            "success": False,
            "error": "run_tests requires EDIT or FULL ACCESS (shell subprocess).",
        }
    try:
        root = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return {"success": False, "error": str(e)}
    if not root.is_dir():
        return {"success": False, "error": "path must be a directory under the workspace."}
    timeout = max(30, min(int(timeout_sec), 600))
    rel = str(root.relative_to(workspace.resolve())).replace("\\", "/")
    if _has_pytest_project(workspace):
        cmd = [sys.executable, "-m", "pytest", rel, "-q", "--tb=short", "-x"]
        runner = "pytest"
    else:
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", rel, "-p", "test_*.py", "-q"]
        runner = "unittest"
    try:
        completed = subprocess.run(
            cmd,
            cwd=workspace,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": f"Tests timed out after {timeout}s",
            "runner": runner,
        }
    stdout = (completed.stdout or "")[:MAX_TEST_OUTPUT]
    stderr = (completed.stderr or "")[:MAX_TEST_OUTPUT]
    ok = completed.returncode == 0
    return {
        "success": ok,
        "runner": runner,
        "command": " ".join(cmd),
        "exit_code": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "error": None if ok else f"Tests failed (exit {completed.returncode}).",
    }