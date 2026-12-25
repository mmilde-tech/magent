# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import subprocess
from pathlib import Path

from magent.config import PermissionMode
from magent.security.permissions import can_write
from magent.security.protected_paths import is_protected_workspace_path

MAX_OUT = 16_000


def _git(workspace: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(workspace.resolve()), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _repo(workspace: Path) -> bool:
    if not (workspace / ".git").exists():
        return False
    try:
        r = _git(workspace, "rev-parse", "--is-inside-work-tree")
        return r.returncode == 0 and "true" in (r.stdout or "").lower()
    except (OSError, subprocess.TimeoutExpired):
        return False


def tool_git_status(workspace: Path, permission: PermissionMode) -> dict:
    if not _repo(workspace):
        return {"success": True, "is_git_repo": False, "message": "Not a git repository."}
    r = _git(workspace, "status", "--short", "--branch")
    return {
        "success": r.returncode == 0,
        "is_git_repo": True,
        "status": (r.stdout or r.stderr or "")[:MAX_OUT],
        "exit_code": r.returncode,
    }


def tool_git_diff(workspace: Path, path: str | None = None, permission: PermissionMode = PermissionMode.EDIT) -> dict:
    if not _repo(workspace):
        return {"success": False, "error": "Not a git repository."}
    args = ["diff"]
    if path:
        args += ["--", path]
    r = _git(workspace, *args)
    return {
        "success": r.returncode == 0,
        "diff": (r.stdout or "")[:MAX_OUT] or "(no diff)",
        "exit_code": r.returncode,
    }


def tool_git_log(workspace: Path, limit: int = 15, permission: PermissionMode = PermissionMode.EDIT) -> dict:
    if not _repo(workspace):
        return {"success": False, "error": "Not a git repository."}
    limit = max(1, min(limit, 50))
    r = _git(workspace, "log", f"-{limit}", "--oneline", "--decorate")
    return {
        "success": r.returncode == 0,
        "log": (r.stdout or r.stderr or "")[:MAX_OUT],
        "exit_code": r.returncode,
    }


def _paths_from_porcelain_z(stdout: str) -> list[str]:
    """Parse `git status --porcelain=v1 -z` (NUL-separated; handles renames and spaced paths)."""
    paths: list[str] = []
    chunks = [c for c in (stdout or "").split("\0") if c]
    i = 0
    while i < len(chunks):
        line = chunks[i]
        if len(line) < 3 or line[2] != " ":
            i += 1
            continue
        xy = line[:2]
        path = line[3:].strip()
        if not path or path.endswith("/"):
            i += 1
            continue
        if xy[0] in "RC":
            i += 1
            if i >= len(chunks):
                break
            new_path = chunks[i].strip()
            if path:
                paths.append(path)
            if new_path and not new_path.endswith("/"):
                paths.append(new_path)
            i += 1
            continue
        paths.append(path)
        i += 1
    return paths


def tool_git_commit(workspace: Path, message: str, permission: PermissionMode) -> dict:
    if not can_write(permission):
        return {"success": False, "error": "Commit denied in read-only mode."}
    if not _repo(workspace):
        return {"success": False, "error": "Not a git repository."}
    if not message.strip():
        return {"success": False, "error": "Commit message required."}
    status = _git(
        workspace,
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
    )
    if not (status.stdout or "").strip():
        return {"success": False, "error": "Nothing to commit (clean working tree)."}
    paths: list[str] = []
    skipped_protected: list[str] = []
    for entry in _paths_from_porcelain_z(status.stdout or ""):
        if is_protected_workspace_path(entry):
            if entry not in skipped_protected:
                skipped_protected.append(entry)
            continue
        paths.append(entry)
    if not paths:
        if skipped_protected:
            return {
                "success": False,
                "error": (
                    "Nothing safe to commit — changed paths are protected "
                    f"({', '.join(skipped_protected[:5])})."
                ),
            }
        return {"success": False, "error": "Nothing to commit (no changed paths)."}
    uniq = list(dict.fromkeys(paths))[:200]
    add = _git(workspace, "add", "--", *uniq)
    if add.returncode != 0:
        return {"success": False, "error": add.stderr or add.stdout or "git add failed"}
    cached = _git(workspace, "diff", "--cached", "--name-only", "-z")
    staged_bad: list[str] = []
    for entry in _paths_from_porcelain_z(cached.stdout or ""):
        if is_protected_workspace_path(entry):
            staged_bad.append(entry)
    if staged_bad:
        _git(workspace, "reset", "HEAD", "--", *staged_bad)
        return {
            "success": False,
            "error": (
                "Refusing to commit protected paths already staged in git: "
                f"{', '.join(staged_bad[:8])}. Unstage them manually."
            ),
        }
    safe = [p for p in uniq if p not in staged_bad]
    if not safe:
        return {"success": False, "error": "Nothing safe to commit after staging check."}
    commit = _git(workspace, "commit", "-m", message.strip(), "--", *safe)
    out: dict = {
        "success": commit.returncode == 0,
        "output": (commit.stdout or commit.stderr or "")[:MAX_OUT],
        "exit_code": commit.returncode,
    }
    if skipped_protected:
        out["skipped_protected_paths"] = skipped_protected[:20]
    return out


def git_snapshot_commit(
    workspace: Path,
    paths: list[str],
    message: str,
    permission: PermissionMode,
) -> str | None:
    """Stage only ``paths`` and commit. Returns UI note or None."""
    if not can_write(permission):
        return None
    if not _repo(workspace):
        return None
    safe = [p for p in paths if p.strip() and not is_protected_workspace_path(p)]
    if not safe:
        return None
    uniq = list(dict.fromkeys(safe))[:200]
    add = _git(workspace, "add", "--", *uniq)
    if add.returncode != 0:
        return f"Git snapshot: add failed — {(add.stderr or add.stdout or '')[:120]}"
    cached = _git(workspace, "diff", "--cached", "--quiet")
    if cached.returncode == 0:
        return None
    commit = _git(workspace, "commit", "-m", message.strip())
    if commit.returncode != 0:
        err = (commit.stderr or commit.stdout or "commit failed").strip()[:160]
        return f"Git snapshot: {err}"
    sha = _git(workspace, "rev-parse", "--short", "HEAD")
    short = (sha.stdout or "").strip() if sha.returncode == 0 else "?"
    return f"Git snapshot: committed {len(uniq)} file(s) as {short} (MAGENT_GIT_AUTO_SNAPSHOT)."
