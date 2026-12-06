# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import STATE_DIR, PermissionMode


SESSION_SAVE_FAILED_USER_HINT = (
    "Session not saved — could not write sessions/<id>.json on disk. "
    "Close that file in the editor, close other mAgent windows, then retry or quit again."
)


def _sessions_dir() -> Path:
    d = STATE_DIR / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class SessionRecord:
    id: str
    workspace: str
    model_id: str
    permission: str
    created_at: str
    updated_at: str
    title: str = ""
    messages: list[dict[str, Any]] = field(default_factory=list)
    modified_files: list[str] = field(default_factory=list)
    token_prompt_in: int = 0
    token_completion_out: int = 0
    token_llm_calls: int = 0
    token_uses_estimates: bool = False

    @staticmethod
    def new(workspace: Path, model_id: str, permission: PermissionMode) -> SessionRecord:
        now = datetime.now(timezone.utc).isoformat()
        return SessionRecord(
            id=uuid.uuid4().hex[:12],
            workspace=str(workspace.resolve()),
            model_id=model_id,
            permission=permission.value,
            created_at=now,
            updated_at=now,
        )

    def touch(self, title: str | None = None) -> None:
        self.updated_at = datetime.now(timezone.utc).isoformat()
        if title and not self.title:
            self.title = title[:120]

    def path(self) -> Path:
        return _sessions_dir() / f"{self.id}.json"

    def save(self) -> None:
        """Write session JSON; atomic replace with Windows-friendly retries."""
        fp = self.path()
        payload = json.dumps(asdict(self), ensure_ascii=False, indent=2)
        tmp = fp.with_suffix(fp.suffix + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        last_err: OSError | None = None
        for attempt in range(8):
            try:
                os.replace(str(tmp), str(fp))
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.05 * (attempt + 1))
            except OSError as exc:
                last_err = exc
                break
        try:
            fp.write_text(payload, encoding="utf-8")
        except OSError as exc:
            if last_err is not None:
                raise last_err from exc
            raise
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass

    @classmethod
    def load(cls, session_id: str) -> SessionRecord | None:
        if not re.fullmatch(r"[a-f0-9]{12}", session_id or ""):
            return None
        fp = _sessions_dir() / f"{session_id}.json"
        if not fp.is_file():
            return None
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        return cls(**data)


def delete_session_record(session_id: str) -> str | None:
    """Remove a saved session file from disk. Returns an error message or None."""
    if not re.fullmatch(r"[a-f0-9]{12}", session_id or ""):
        return "Invalid session id"
    fp = _sessions_dir() / f"{session_id}.json"
    if not fp.is_file():
        return "Session not found"
    try:
        fp.unlink()
    except OSError as exc:
        return str(exc)
    return None


def delete_all_session_records() -> tuple[int, str | None]:
    """Remove every saved session file. Returns (count_deleted, error message or None)."""
    deleted = 0
    for fp in list(_sessions_dir().glob("*.json")):
        try:
            fp.unlink()
            deleted += 1
        except OSError as exc:
            return deleted, str(exc)
    return deleted, None


def list_sessions(limit: int = 30) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for fp in sorted(_sessions_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            rows.append(
                {
                    "id": data.get("id", fp.stem),
                    "title": data.get("title") or "(untitled)",
                    "workspace": data.get("workspace", ""),
                    "updated_at": data.get("updated_at", ""),
                }
            )
        except (json.JSONDecodeError, OSError):
            continue
        if len(rows) >= limit:
            break
    return rows
