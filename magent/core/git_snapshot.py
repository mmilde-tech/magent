# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Optional git snapshot after successful edits (Aider-style undo via git)."""

from __future__ import annotations

from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.security.protected_paths import is_protected_workspace_path
from magent.tools import git as git_tools


def maybe_git_snapshot_after_turn(
    workspace: Path,
    touched_paths: set[str],
    *,
    permission: PermissionMode,
    user_preview: str,
) -> str | None:
    if not config.GIT_AUTO_SNAPSHOT:
        return None
    if permission == PermissionMode.READ_ONLY:
        return None
    if not touched_paths:
        return None
    paths = [
        p.replace("\\", "/")
        for p in sorted(touched_paths)
        if p and not is_protected_workspace_path(p)
    ]
    if not paths:
        return None
    preview = (user_preview or "turn").strip().replace("\n", " ")[:72]
    msg = f"mAgent: {preview}"
    co = f"Co-authored-by: mAgent <local>"
    full = f"{msg}\n\n{co}"
    return git_tools.git_snapshot_commit(workspace, paths, full, permission)