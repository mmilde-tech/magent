# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import difflib
import hashlib
import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from magent.config import BACKUP_RETENTION_DIRS, STATE_DIR

CHANGES_LOG = "changes.jsonl"


def _workspace_key(workspace: Path) -> str:
    h = hashlib.sha256(str(workspace.resolve()).encode()).hexdigest()[:12]
    return h


@dataclass
class ChangeRecord:
    relative_path: str
    backup_file: Path
    timestamp: str
    operation: str


@dataclass
class BackupStore:
    workspace: Path
    root: Path = field(init=False)
    changes: list[ChangeRecord] = field(default_factory=list)
    _seq: int = field(default=0, repr=False)

    def __post_init__(self) -> None:
        key = _workspace_key(self.workspace)
        self.root = STATE_DIR / "backups" / key
        self.root.mkdir(parents=True, exist_ok=True)
        self._load_changes_log()

    def _changes_log_path(self) -> Path:
        return self.root / CHANGES_LOG

    def _load_changes_log(self) -> None:
        path = self._changes_log_path()
        if not path.is_file():
            return
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            op = str(row.get("operation", ""))
            bf = Path(row.get("backup_file", "") or "")
            if op == "created_file":
                if not bf or not bf.is_file():
                    continue
            elif not bf.is_file():
                continue
            self.changes.append(
                ChangeRecord(
                    relative_path=str(row.get("relative_path", "")),
                    backup_file=bf,
                    timestamp=str(row.get("timestamp", "")),
                    operation=str(row.get("operation", "")),
                )
            )

    def _append_changes_log(self, rec: ChangeRecord) -> None:
        path = self._changes_log_path()
        row = {
            "relative_path": rec.relative_path,
            "backup_file": str(rec.backup_file),
            "timestamp": rec.timestamp,
            "operation": rec.operation,
        }
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _stamp(self) -> str:
        self._seq += 1
        base = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        return f"{base}_{self._seq}"

    def _prune_old_backup_dirs(self) -> None:
        dirs = sorted(
            (p for p in self.root.iterdir() if p.is_dir()),
            key=lambda p: p.name,
        )
        while len(dirs) > max(10, BACKUP_RETENTION_DIRS):
            old = dirs.pop(0)
            shutil.rmtree(old, ignore_errors=True)

    def backup_before_write(
        self,
        target: Path,
        relative_path: str,
        operation: str,
        *,
        created: bool = False,
    ) -> Path | None:
        """Copy existing file into backups tree; return backup path or None if new file."""
        dest_dir = self.root / self._stamp()
        dest_dir.mkdir(parents=True, exist_ok=True)
        self._prune_old_backup_dirs()
        if created or not target.is_file():
            return None
        safe_name = relative_path.replace("\\", "__").replace("/", "__")
        backup_path = dest_dir / safe_name
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup_path)
        rec = ChangeRecord(
            relative_path=relative_path.replace("\\", "/"),
            backup_file=backup_path,
            timestamp=dest_dir.name,
            operation=operation,
        )
        self.changes.append(rec)
        self._append_changes_log(rec)
        return backup_path

    def record_created_file(self, relative_path: str) -> None:
        """Persist a rollback marker for a file created in this session."""
        dest_dir = self.root / self._stamp()
        dest_dir.mkdir(parents=True, exist_ok=True)
        self._prune_old_backup_dirs()
        rel = relative_path.replace("\\", "/")
        marker = dest_dir / ".created"
        marker.write_text(rel, encoding="utf-8")
        rec = ChangeRecord(
            relative_path=rel,
            backup_file=marker,
            timestamp=dest_dir.name,
            operation="created_file",
        )
        self.changes.append(rec)
        self._append_changes_log(rec)

    def latest_for(self, relative_path: str) -> ChangeRecord | None:
        rel = relative_path.replace("\\", "/")
        for rec in reversed(self.changes):
            if rec.relative_path == rel:
                return rec
        return None

    def restore_last(self, relative_path: str) -> dict:
        """Restore workspace file from the latest pre-write backup for this path."""
        return self.rollback(relative_path)

    def rollback(self, relative_path: str) -> dict:
        rec = self.latest_for(relative_path)
        if not rec:
            return {"success": False, "error": f"No backup for {relative_path}"}
        rel = relative_path.replace("\\", "/")
        target = self.workspace / rel
        if rec.operation == "created_file":
            if target.is_file():
                try:
                    target.unlink()
                except OSError as exc:
                    return {"success": False, "error": str(exc)}
            return {"success": True, "path": rel, "removed_created_file": True}
        if not rec.backup_file.is_file():
            return {"success": False, "error": f"No backup file for {relative_path}"}
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rec.backup_file, target)
        return {"success": True, "path": rel, "restored_from": str(rec.backup_file)}

    def diff_against_backup(
        self,
        relative_path: str,
        *,
        compare_empty_if_no_backup: bool = False,
    ) -> dict:
        from magent.security.diff_format import diff_line_stats

        rel = relative_path.replace("\\", "/")
        rec = self.latest_for(rel)
        target = self.workspace / rel
        if not target.is_file():
            return {"success": False, "error": f"File not in workspace: {rel}"}
        current = target.read_text(encoding="utf-8", errors="replace")
        if not rec:
            if compare_empty_if_no_backup:
                original = ""
            else:
                return {
                    "success": True,
                    "path": rel,
                    "diff": "(no backup — file was not modified via agent yet)",
                    "lines_added": 0,
                    "lines_removed": 0,
                }
        else:
            original = rec.backup_file.read_text(encoding="utf-8", errors="replace")
        lines = difflib.unified_diff(
            original.splitlines(keepends=True),
            current.splitlines(keepends=True),
            fromfile=f"{rel} (before)",
            tofile=f"{rel} (after)",
            n=3,
        )
        text = "".join(lines) or "(no textual difference)"
        added, removed = diff_line_stats(text) if text.startswith("---") else (0, 0)
        return {
            "success": True,
            "path": rel,
            "diff": text[:12000],
            "lines_added": added,
            "lines_removed": removed,
        }

    def recent_changes(self, limit: int = 20) -> list[dict]:
        out: list[dict] = []
        for rec in reversed(self.changes[-limit:]):
            out.append(
                {
                    "path": rec.relative_path,
                    "timestamp": rec.timestamp,
                    "operation": rec.operation,
                    "backup": str(rec.backup_file),
                }
            )
        return out

    def _rewrite_changes_log(self) -> None:
        path = self._changes_log_path()
        rows: list[str] = []
        for rec in self.changes:
            rows.append(
                json.dumps(
                    {
                        "relative_path": rec.relative_path,
                        "backup_file": str(rec.backup_file),
                        "timestamp": rec.timestamp,
                        "operation": rec.operation,
                    },
                    ensure_ascii=False,
                )
            )
        if rows:
            path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        elif path.is_file():
            path.write_text("", encoding="utf-8")

    def undo_changes_from(self, start_index: int) -> dict:
        """Revert every backup record from start_index onward (whole turn)."""
        if start_index < 0 or start_index > len(self.changes):
            return {"success": False, "error": "Invalid undo mark"}
        batch = self.changes[start_index:]
        if not batch:
            return {"success": False, "error": "Last turn made no tracked file changes"}
        restored: list[str] = []
        removed: list[str] = []
        errors: list[str] = []
        for rec in reversed(batch):
            rel = rec.relative_path
            target = self.workspace / rel
            try:
                if rec.operation == "created_file":
                    if target.is_file():
                        target.unlink()
                        removed.append(rel)
                elif rec.backup_file.is_file():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(rec.backup_file, target)
                    restored.append(rel)
                else:
                    errors.append(f"{rel}: missing backup file")
            except OSError as exc:
                errors.append(f"{rel}: {exc}")
        self.changes = self.changes[:start_index]
        self._rewrite_changes_log()
        return {
            "success": not errors,
            "restored": restored,
            "removed_created": removed,
            "errors": errors,
        }
