# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Discover and load agent skills (SKILL.md trees)."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from magent import config

MAX_SKILL_BODY_CHARS = 14_000
_FRONT_MATTER = re.compile(r"^---\s*\n.*?\n---\s*\n", re.DOTALL)


@dataclass(frozen=True)
class SkillEntry:
    name: str
    description: str
    path: Path
    source: str  # "workspace" | "global" | "bundled" | "plugin" (opencode-figma's own skills)
    triggers: tuple[str, ...] = ()  # words or phrases that make this skill fit a request
    packages: tuple[str, ...] = ()  # only for projects whose package.json names one of these
    needs: tuple[str, ...] = ()  # "code": only when the workspace already has project files


def _starter_skills_dir() -> Path:
    override = os.environ.get("MAGENT_STARTER_SKILLS_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return config.PACKAGE_DIR / "starter-skills"


def workspace_skills_dir(workspace: Path) -> Path:
    return workspace.resolve() / ".local-agent" / "skills"


def global_skills_dir() -> Path:
    return config.STATE_DIR / "skills"


_SEED_IGNORE = ("evals", "__pycache__", "*.pyc")


def _sync_skill_dir(src: Path, dest: Path) -> None:
    """Copy src over dest in place, skipping unchanged files.

    No delete-then-copy: on Windows rmtree can fail on open files and a following
    copytree then raises WinError 183 (also races with concurrent bridge requests).
    """
    ignore = shutil.ignore_patterns(*_SEED_IGNORE)
    dest.mkdir(parents=True, exist_ok=True)
    ignored = set(ignore(str(src), [p.name for p in src.iterdir()]))
    for item in src.iterdir():
        if item.name in ignored:
            continue
        target = dest / item.name
        try:
            if item.is_dir():
                _sync_skill_dir(item, target)
            elif not target.is_file() or target.read_bytes() != item.read_bytes():
                shutil.copy2(item, target)
        except OSError:
            continue  # best effort: a locked file keeps its previous content


def seed_starter_skills(*targets: Path) -> None:
    """Copy bundled starter-skills into each target dir (same name replaces)."""
    src = _starter_skills_dir()
    if not src.is_dir():
        return
    for target in targets:
        target.mkdir(parents=True, exist_ok=True)
        for child in src.iterdir():
            if not child.is_dir():
                continue
            skill_file = child / "SKILL.md"
            if not skill_file.is_file():
                continue
            dest = target / child.name
            _sync_skill_dir(child, dest)


def ensure_skills_dirs(workspace: Path) -> None:
    ws_dir = workspace_skills_dir(workspace)
    gl_dir = global_skills_dir()
    ws_dir.mkdir(parents=True, exist_ok=True)
    gl_dir.mkdir(parents=True, exist_ok=True)
    seed_starter_skills(ws_dir, gl_dir)


def _parse_skill_meta(text: str) -> tuple[str, str]:
    """Return (name, description) from front matter or headings."""
    name = ""
    desc = ""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            block = text[3:end]
            for line in block.splitlines():
                if line.startswith("name:"):
                    name = line.split(":", 1)[1].strip().strip('"')
                elif line.startswith("description:"):
                    desc = line.split(":", 1)[1].strip().strip('"')
    if not name:
        m = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
        if m:
            name = m.group(1).strip()
    if not desc and name:
        desc = f"Skill {name}"
    return name, desc


def _read_skill_file(path: Path, source: str) -> SkillEntry | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if not text.strip():
        return None
    name, desc = _parse_skill_meta(text)
    if not name:
        name = path.parent.name
    return SkillEntry(
        name=name,
        description=desc,
        path=path,
        source=source,
        triggers=_meta_list(text, "triggers"),
        packages=_meta_list(text, "packages"),
        needs=_meta_list(text, "needs"),
    )


def _meta_list(text: str, key: str) -> tuple[str, ...]:
    """``key: a, b`` from the front matter."""
    block = text[3:].split("\n---", 1)[0] if text.startswith("---") else ""
    m = re.search(rf"^{key}:(.*)$", block, re.M)
    return tuple(v.strip().strip("\"'[]").lower() for v in m.group(1).split(",") if v.strip()) if m else ()


SKILL_TAG = "[mAgent skill]"


def workspace_has_project_files(workspace: Path) -> bool:
    """True when the workspace holds any file outside hidden folders (``.local-agent``, ``.git`` …)."""
    try:
        stack = [workspace]
        while stack:
            for child in stack.pop().iterdir():
                if child.name.startswith(".") or child.name in ("node_modules", "__pycache__"):
                    continue
                if child.is_file():
                    return True
                if child.is_dir():
                    stack.append(child)
    except OSError:
        return True  # unreadable: do not hide skills
    return False


def _trigger_matches(trigger: str, asked: str) -> bool:
    """A trigger also matches its longer forms ("drag" finds "dragging"); ``excel$`` matches the whole
    word only (not "excellent")."""
    whole = trigger.endswith("$")
    word = trigger[:-1] if whole else trigger
    if not word:
        return False
    tail = r"(?!\w)" if whole else ""
    return re.search(rf"(?<!\w){re.escape(word)}{tail}", asked) is not None


def select_skills(workspace: Path, user_text: str, *, limit: int = 2) -> list[SkillEntry]:
    """Skills that fit the request: named by the user, or with a matching trigger word.

    A skill with ``needs: code`` (debugging, extending an app) is skipped in an empty workspace unless the
    user names it: words like "fix errors" in a build-from-scratch request do not make it a bug hunt.
    """
    asked = " ".join(user_text.lower().split())
    has_code: bool | None = None
    try:
        package = (workspace / "package.json").read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        package = ""
    scored: list[tuple[int, SkillEntry]] = []
    for ent in discover_skills(workspace):
        name = ent.name.lower()
        score = 10 if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", asked) and "-" in name else 0
        if not score and ent.packages and not any(f'"{p}"' in package for p in ent.packages):
            continue
        if not score and "code" in ent.needs:
            if has_code is None:
                has_code = workspace_has_project_files(workspace)
            if not has_code:
                continue
        if "figma-tools" in ent.needs and not _figma_tools_on():
            continue  # it drives the figma_* tools: useless (and misleading) without them
        if ent.source == "plugin" and not score:
            continue  # the Figma turn picks the plugin's skills itself
        score += sum(1 for t in ent.triggers if _trigger_matches(t, asked))
        if score:
            # The user's own skills win over the general ones that ship with mAgent.
            own = not (_starter_skills_dir() / ent.path.parent.name).is_dir()
            scored.append((score * 2 + own, ent))
    scored.sort(key=lambda row: -row[0])
    return [ent for _score, ent in scored[:limit]]


def skills_turn_suffix(workspace: Path, entries: list[SkillEntry]) -> str:
    parts = [body for e in entries if (body := load_skill_body(workspace, e.name)[0])]
    if not parts:
        return ""
    return f"\n\n---\n{SKILL_TAG} Follow this for the task.\n" + "\n\n".join(parts)


def _figma_tools_on() -> bool:
    from magent.core.figma_config import figma_tools_enabled

    return figma_tools_enabled()


def _plugin_skills_dir() -> Path | None:
    from magent.core.figma_catalog import plugin_skills_dir

    return plugin_skills_dir()


def discover_skills(workspace: Path) -> list[SkillEntry]:
    """Workspace skills override global skills with the same folder name; both override the skills of
    an integration plugin (opencode-figma's own, while its tools are on)."""
    by_name: dict[str, SkillEntry] = {}
    plugin = _plugin_skills_dir()
    if plugin is not None:
        for child in sorted(plugin.iterdir()):
            skill = child / "SKILL.md"
            if skill.is_file():
                ent = _read_skill_file(skill, "plugin")
                if ent:
                    by_name[child.name] = ent
    gl = global_skills_dir()
    if gl.is_dir():
        for child in sorted(gl.iterdir()):
            skill = child / "SKILL.md"
            if skill.is_file():
                ent = _read_skill_file(skill, "global")
                if ent:
                    by_name[child.name] = ent
    ws = workspace_skills_dir(workspace)
    if ws.is_dir():
        for child in sorted(ws.iterdir()):
            skill = child / "SKILL.md"
            if skill.is_file():
                ent = _read_skill_file(skill, "workspace")
                if ent:
                    by_name[child.name] = ent
    return sorted(by_name.values(), key=lambda e: e.name.lower())


def load_skill_body(workspace: Path, name: str) -> tuple[str | None, str | None]:
    """Return (markdown body, error). Name may be folder name or front-matter name."""
    key = name.strip().lower()
    for ent in discover_skills(workspace):
        if ent.name.lower() == key or ent.path.parent.name.lower() == key:
            try:
                text = ent.path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                return None, str(exc)
            body = _FRONT_MATTER.sub("", text, count=1).strip() or text.strip()
            if len(body) > MAX_SKILL_BODY_CHARS:
                body = body[:MAX_SKILL_BODY_CHARS] + "\n\n… (skill truncated)"
            header = f"# Skill: {ent.name} ({ent.source})\n\n"
            return header + body, None
    return None, f"No skill named {name!r}. Use list_skills."


def skills_prompt_summary(workspace: Path) -> str:
    # Plugin skills are named in the Figma turn text instead: the system prompt stays small and stable.
    entries = [e for e in discover_skills(workspace) if e.source != "plugin"]
    if not entries:
        return ""
    lines = [f"- **{e.name}** ({e.source}): {e.description}" for e in entries[:24]]
    if len(entries) > 24:
        lines.append(f"- … and {len(entries) - 24} more (use list_skills)")
    return "\n".join(lines)