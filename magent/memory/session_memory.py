# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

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

from magent.config import STATE_DIR, PermissionMode


SESSION_SAVE_FAILED_USER_HINT = (
    "Session not saved — could not write sessions/<id>.json on disk. "
    "Close that file in the editor, close other mAgent windows, then retry or quit again."
)


def _sessions_dir() -> Path:
    d = STATE_DIR / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def workspace_path_key(path: str) -> str:
    """Normalize workspace paths for session list/filter (Windows-safe)."""
    if not path:
        return ""
    try:
        return os.path.normcase(str(Path(path).expanduser().resolve()))
    except OSError:
        return os.path.normcase(os.path.normpath(path))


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


def delete_all_session_records(*, workspace: str | None = None) -> tuple[int, str | None]:
    """Remove saved session files. Optional workspace scope. Returns (count_deleted, error)."""
    scope = workspace_path_key(workspace) if workspace else None
    deleted = 0
    for fp in list(_sessions_dir().glob("*.json")):
        try:
            if scope:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if workspace_path_key(str(data.get("workspace", ""))) != scope:
                    continue
            fp.unlink()
            deleted += 1
        except json.JSONDecodeError:
            continue
        except OSError as exc:
            return deleted, str(exc)
    return deleted, None


def _user_text_from_message(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                if isinstance(part.get("text"), str):
                    parts.append(part["text"])
        return "\n".join(parts)
    return ""


def session_display_title(data: dict[str, Any]) -> str:
    title = str(data.get("title") or "").strip()
    if title:
        return title[:120]
    try:
        from magent.core.harness_user_suffix import strip_harness_from_user_message
    except ImportError:
        strip_harness_from_user_message = lambda t: t  # type: ignore[assignment]
    for msg in data.get("messages") or []:
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        raw = strip_harness_from_user_message(_user_text_from_message(msg.get("content")))
        preview = " ".join(raw.split()).strip()
        if preview:
            return preview[:72] + ("…" if len(preview) > 72 else "")
    return "(untitled)"


def session_has_transcript(data: dict[str, Any]) -> bool:
    try:
        if int(data.get("token_llm_calls") or 0) > 0:
            return True
    except (TypeError, ValueError):
        pass
    if str(data.get("title") or "").strip():
        return True
    messages = data.get("messages") or []
    if not isinstance(messages, list) or not messages:
        return False
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        if role == "user":
            if _user_text_from_message(msg.get("content")).strip():
                return True
        if role == "assistant":
            if _user_text_from_message(msg.get("content")).strip():
                return True
            if msg.get("tool_calls"):
                return True
    return False


def latest_resumable_session(workspace: str) -> str | None:
    """Most recent saved session for this workspace that has conversation history."""
    for row in list_sessions(limit=40, workspace=workspace):
        sid = row.get("id", "")
        if not sid:
            continue
        rec = SessionRecord.load(sid)
        if rec and rec.messages:
            return sid
    return None


def list_sessions(limit: int = 30, *, workspace: str | None = None) -> list[dict[str, str]]:
    scope = workspace_path_key(workspace) if workspace else None
    rows: list[dict[str, str]] = []
    for fp in sorted(_sessions_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            if not session_has_transcript(data):
                continue
            row_ws = str(data.get("workspace", ""))
            if scope and workspace_path_key(row_ws) != scope:
                continue
            rows.append(
                {
                    "id": data.get("id", fp.stem),
                    "title": session_display_title(data),
                    "workspace": row_ws,
                    "updated_at": data.get("updated_at", ""),
                }
            )
        except (json.JSONDecodeError, OSError):
            continue
        if len(rows) >= limit:
            break
    return rows
