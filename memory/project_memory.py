# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from pathlib import Path

MEMORY_DIR_NAME = ".local-agent"
SUBDIR = "project_memory"
FILES = ("overview.md", "architecture.md", "conventions.md", "dependencies.md", "decisions.md")
SESSION_FILES = ("project_memory.md", "project_history.md")
HISTORY_FILE = "project_history.md"
NORTH_STAR_FILE = "project_memory.md"
AUTO_START = "<!-- magent:auto:start -->"
AUTO_END = "<!-- magent:auto:end -->"


def _ensure_history_files(workspace: Path) -> None:
    root = project_memory_root(workspace)
    hist = root / HISTORY_FILE
    if not hist.is_file() or hist.stat().st_size < 20:
        hist.write_text(
            "# Project history\n\n"
            "Chronological log of mAgent sessions and tasks (auto-appended after each turn).\n\n",
            encoding="utf-8",
        )
    north = root / NORTH_STAR_FILE
    north_text = north.read_text(encoding="utf-8", errors="replace") if north.is_file() else ""
    if not north.is_file() or AUTO_START not in north_text:
        manual = north_text.strip() if north_text.strip() else ""
        if manual.startswith("# Project Memory") and len(manual) < 220:
            manual = ""
        north.write_text(
            "# Project memory (north star)\n\n"
            "Curated continuity for new sessions — updated automatically from recent work.\n"
            "You can add **Manual notes** below the auto block anytime.\n\n"
            f"{AUTO_START}\n"
            "## Current focus\n_(No turns recorded yet.)_\n\n"
            "## Recent work\n- Run a task or `/project analyze` to seed memory.\n\n"
            "## Open threads\n- None.\n"
            f"{AUTO_END}\n\n"
            "## Manual notes\n\n"
            f"{manual}\n",
            encoding="utf-8",
        )


def project_memory_root(workspace: Path) -> Path:
    return workspace.resolve() / MEMORY_DIR_NAME / SUBDIR


def ensure_project_memory(workspace: Path) -> Path:
    agent_root = workspace.resolve() / MEMORY_DIR_NAME
    agent_root.mkdir(parents=True, exist_ok=True)
    gitignore = agent_root / ".gitignore"
    template = "# mAgent local state\n*\n!.gitignore\n"
    if not gitignore.is_file():
        gitignore.write_text(template, encoding="utf-8")
    else:
        try:
            body = gitignore.read_text(encoding="utf-8", errors="replace")
            if "*" not in body:
                gitignore.write_text(template, encoding="utf-8")
        except OSError:
            pass
    root = project_memory_root(workspace)
    root.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        fp = root / name
        if not fp.exists():
            fp.write_text(f"# {name.replace('.md', '').title()}\n\n_(Not yet analyzed.)_\n", encoding="utf-8")
    _ensure_history_files(workspace)
    return root


def load_project_memory_summary(workspace: Path, max_chars: int = 2800) -> str:
    from memory.project_history import load_session_continuity

    root = project_memory_root(workspace)
    if not root.is_dir():
        return ""
    parts: list[str] = []
    continuity = load_session_continuity(workspace, max_chars=max(1200, max_chars // 3))
    if continuity:
        parts.append(continuity)
    for name in FILES:
        fp = root / name
        if not fp.is_file():
            continue
        text = fp.read_text(encoding="utf-8", errors="replace").strip()
        if text and "Not yet analyzed" not in text:
            parts.append(f"## {name}\n{text}")
    body = "\n\n".join(parts)
    if len(body) > max_chars:
        body = body[:max_chars] + "\n… (truncated)"
    return body


def load_stable_project_memory(workspace: Path, max_chars: int = 2800) -> str:
    """The user's manual notes plus analyzed project files; nothing that changes every turn."""
    root = project_memory_root(workspace)
    parts: list[str] = []
    try:
        north = (root / NORTH_STAR_FILE).read_text(encoding="utf-8", errors="replace")
    except OSError:
        north = ""
    notes = north.split("## Manual notes", 1)[1].strip() if "## Manual notes" in north else ""
    if notes:
        parts.append(f"## Notes from the user\n{notes}")
    for name in FILES:
        fp = root / name
        text = fp.read_text(encoding="utf-8", errors="replace").strip() if fp.is_file() else ""
        if text and "Not yet analyzed" not in text:
            parts.append(f"## {name}\n{text}")
    body = "\n\n".join(parts)
    return body if len(body) <= max_chars else body[:max_chars] + "\n… (truncated)"


def list_memory_files(workspace: Path) -> list[str]:
    root = project_memory_root(workspace)
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.glob("*.md"))
