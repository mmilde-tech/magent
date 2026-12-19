# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from memory.project_memory import (
    AUTO_END,
    AUTO_START,
    HISTORY_FILE,
    NORTH_STAR_FILE,
    ensure_project_memory,
    project_memory_root,
)

MAX_HISTORY_ENTRIES = 48
RECENT_BULLETS = 12


@dataclass
class TurnMemoryRecord:
    session_id: str
    user_text: str
    mode_label: str
    finished: bool
    error: str | None
    assistant_preview: str
    iterations: int
    files_modified: list[str]


def _history_path(workspace: Path) -> Path:
    return project_memory_root(workspace) / HISTORY_FILE


def _north_star_path(workspace: Path) -> Path:
    return project_memory_root(workspace) / NORTH_STAR_FILE


def _clip(text: str, limit: int) -> str:
    one = " ".join(text.split())
    if len(one) <= limit:
        return one
    return one[: limit - 1] + "…"


def _format_entry(record: TurnMemoryRecord) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    user = _clip(record.user_text, 400)
    lines = [
        f"## {ts} · session `{record.session_id[:8]}` · {record.mode_label}",
        f"- **Task:** {user}",
        f"- **Outcome:** {'completed' if record.finished and not record.error else 'incomplete'}",
    ]
    if record.error:
        lines.append(f"- **Error:** {_clip(record.error, 300)}")
    if record.assistant_preview:
        lines.append(f"- **Summary:** {_clip(record.assistant_preview, 600)}")
    if record.files_modified:
        shown = record.files_modified[-8:]
        lines.append(f"- **Files touched:** {', '.join(shown)}")
    lines.append(f"- **Steps:** {record.iterations}")
    return "\n".join(lines) + "\n\n"


def _split_entries(body: str) -> list[str]:
    chunks = re.split(r"(?=^## \d{4}-\d{2}-\d{2})", body, flags=re.MULTILINE)
    return [c for c in chunks if c.strip().startswith("## ")]


def append_turn_memory(workspace: Path, record: TurnMemoryRecord) -> None:
    """Append one turn to project_history.md and refresh project_memory.md auto block."""
    ensure_project_memory(workspace)
    hist = _history_path(workspace)
    body = hist.read_text(encoding="utf-8", errors="replace")
    if not body.endswith("\n"):
        body += "\n"
    body += _format_entry(record)
    entries = _split_entries(body)
    if len(entries) > MAX_HISTORY_ENTRIES:
        header, _ = _split_header(body)
        body = header + "".join(entries[-MAX_HISTORY_ENTRIES:])
    hist.write_text(body, encoding="utf-8")
    refresh_north_star(workspace)


def _split_header(body: str) -> tuple[str, list[str]]:
    entries = _split_entries(body)
    if not entries:
        return body, []
    idx = body.find(entries[0])
    header = body[:idx]
    return header, entries


def refresh_north_star(workspace: Path) -> None:
    ensure_project_memory(workspace)
    hist = _history_path(workspace)
    body = hist.read_text(encoding="utf-8", errors="replace")
    entries = _split_entries(body)
    if not entries:
        return

    last = entries[-1]
    focus = ""
    for line in last.splitlines():
        if line.strip().startswith("- **Task:**"):
            focus = line.split(":**", 1)[-1].strip()
            break

    bullets: list[str] = []
    open_threads: list[str] = []
    for entry in entries[-RECENT_BULLETS:]:
        title = entry.splitlines()[0].replace("## ", "").strip()
        task = ""
        err = ""
        files = ""
        for line in entry.splitlines():
            if "**Task:**" in line:
                task = line.split(":**", 1)[-1].strip()
            elif "**Error:**" in line:
                err = line.split(":**", 1)[-1].strip()
            elif "**Files touched:**" in line:
                files = line.split(":**", 1)[-1].strip()
        if task:
            bit = f"- {title}: {task}"
            if files:
                bit += f" ({files})"
            bullets.append(bit)
        if err:
            open_threads.append(f"- {title}: {err}")

    auto = (
        "## Current focus\n"
        f"{focus or '_(See recent work below.)_'}\n\n"
        "## Recent work\n"
        + ("\n".join(reversed(bullets)) if bullets else "- _(No tasks yet.)_")
        + "\n\n## Open threads\n"
        + ("\n".join(open_threads[-6:]) if open_threads else "- None recorded.")
        + "\n"
    )

    north = _north_star_path(workspace)
    text = north.read_text(encoding="utf-8", errors="replace")
    if AUTO_START in text and AUTO_END in text:
        before, rest = text.split(AUTO_START, 1)
        _, after = rest.split(AUTO_END, 1)
        text = f"{before.rstrip()}\n\n{AUTO_START}\n{auto}{AUTO_END}{after}"
    else:
        text = (
            "# Project memory (north star)\n\n"
            f"{AUTO_START}\n{auto}{AUTO_END}\n\n## Manual notes\n\n"
        )
    north.write_text(text, encoding="utf-8")


def clear_turn_history(workspace: Path) -> int:
    """Drop auto-recorded tasks/open threads; keep manual notes. Returns entries removed."""
    ensure_project_memory(workspace)
    hist = _history_path(workspace)
    header, entries = _split_header(hist.read_text(encoding="utf-8", errors="replace"))
    if entries:
        hist.write_text(header, encoding="utf-8")
    north = _north_star_path(workspace)
    text = north.read_text(encoding="utf-8", errors="replace")
    if AUTO_START in text and AUTO_END in text:
        before, rest = text.split(AUTO_START, 1)
        _, after = rest.split(AUTO_END, 1)
        auto = (
            "## Current focus\n_(No turns recorded yet.)_\n\n"
            "## Recent work\n- Run a task or `/project analyze` to seed memory.\n\n"
            "## Open threads\n- None.\n"
        )
        north.write_text(f"{before.rstrip()}\n\n{AUTO_START}\n{auto}{AUTO_END}{after}", encoding="utf-8")
    return len(entries)


def recent_work_suffix(workspace: Path, *, limit: int = 5, max_chars: int = 1500) -> str:
    """Last changes with their cause, newest first, for the user message."""
    try:
        body = _history_path(workspace).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    rows: list[str] = []
    for entry in reversed(_split_entries(body)):
        part = {
            key: line.split(":**", 1)[1].strip()
            for line in entry.splitlines()
            for key in ("Task", "Summary", "Files touched")
            if line.startswith(f"- **{key}:**")
        }
        summary = part.get("Summary", "")
        # Cancelled turns and turns without a reply say nothing about the code.
        if "Files touched" not in part or not summary or summary.startswith(
            ("Turn cancelled", "Task finished —")
        ):
            continue
        rows.append(
            f"- {_clip(part.get('Task', ''), 90)} → {_clip(summary, 260)} [{part['Files touched']}]"
        )
        if len(rows) >= limit:
            break
    if not rows:
        return ""
    text = "\n".join(rows)[:max_chars]
    return (
        "\n\n---\n[mAgent recent work] Earlier changes in this project, newest first. "
        f"Background only, not a request:\n{text}"
    )


def load_session_continuity(workspace: Path, *, max_chars: int = 3200) -> str:
    """North star + recent history tail for the system prompt."""
    root = project_memory_root(workspace)
    if not root.is_dir():
        return ""
    parts: list[str] = []
    north = root / NORTH_STAR_FILE
    if north.is_file():
        t = north.read_text(encoding="utf-8", errors="replace").strip()
        if t and "No turns recorded yet" not in t:
            parts.append(f"### {NORTH_STAR_FILE}\n{t}")
    hist = root / HISTORY_FILE
    if hist.is_file():
        entries = _split_entries(hist.read_text(encoding="utf-8", errors="replace"))
        if entries:
            tail = "\n\n".join(entries[-6:])
            parts.append(f"### Recent history (last turns)\n{tail}")
    body = "\n\n".join(parts)
    if len(body) > max_chars:
        body = body[:max_chars] + "\n… (truncated)"
    return body