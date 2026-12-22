# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Restore workspace files from mAgent's pre-edit backups (per-path rollback)."""

from __future__ import annotations

from pathlib import Path

from magent.config import PermissionMode
from magent.security.backups import BackupStore
from magent.security.workspace_guard import resolve_in_workspace


def tool_list_file_backups(
    workspace: Path,
    path: str = "",
    *,
    limit: int = 15,
) -> dict:
    store = BackupStore(workspace)
    rows = store.recent_changes(limit=max(1, min(limit, 50)))
    rel = path.strip().replace("\\", "/") if path else ""
    if rel:
        rows = [r for r in rows if r.get("path") == rel]
    return {
        "success": True,
        "count": len(rows),
        "changes": rows,
        "hint": (
            "Each row is the latest backup for that path this session. "
            "Use restore_file to copy backup bytes back to the workspace."
        ),
    }


def tool_restore_file(
    workspace: Path,
    path: str,
    permission: PermissionMode,
    backups: BackupStore | None,
) -> dict:
    if permission == PermissionMode.READ_ONLY:
        return {
            "success": False,
            "error": "restore_file needs EDIT or FULL permission (/permissions).",
        }
    if backups is None:
        return {"success": False, "error": "No backup store for this session."}
    try:
        resolved = resolve_in_workspace(workspace, path)
    except PermissionError as exc:
        return {"success": False, "error": str(exc)}
    rel = str(resolved.relative_to(workspace.resolve())).replace("\\", "/")
    result = backups.rollback(rel)
    if result.get("success"):
        result["hint"] = (
            "Restored from mAgent pre-edit backup. User can also /undo the whole last turn."
        )
    return result