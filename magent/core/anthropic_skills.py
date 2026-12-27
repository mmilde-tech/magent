# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Anthropic's public skills (https://github.com/anthropics/skills), used when a request fits one.

The catalog (``skill_catalog/anthropic.json``, made by ``scripts/update_anthropic_skills.py``) pins one commit and
lists each skill's trigger words and every file with its SHA-256. Per request:

1. ``match`` finds the best fitting skill by its trigger words (no model call, no network).
2. The user approves it: once, always (remembered for that skill), or not this session —
   ``ANTHROPIC_SKILLS_AUTO_APPROVE`` approves every skill. Autonomous mode only uses skills approved "always".
3. On first use the skill is downloaded from raw.githubusercontent.com at the pinned commit; a file whose size or
   hash differs from the catalog is refused. Internet off: only skills downloaded before are used.
4. Its SKILL.md goes into the request (with the folder path, which the agent may read for the skill's reference
   files and scripts) and replaces the bundled starter skill for the same topic.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from magent import config

MAX_BODY_CHARS = 14_000
_DOWNLOAD_TIMEOUT = 30.0
_COMPLETE = ".magent-complete"
_lock = threading.Lock()
_declined: set[str] = set()  # "not this session"
_catalog_cache: dict[str, Any] | None = None


@dataclass(frozen=True)
class CatalogSkill:
    name: str
    description: str
    triggers: tuple[str, ...]
    replaces: tuple[str, ...]
    files: tuple[tuple[str, int, str], ...]

    @property
    def size(self) -> int:
        return sum(f[1] for f in self.files)


class SkillDownloadError(RuntimeError):
    pass


# --- Catalog ------------------------------------------------------------------------------------------


def catalog_path() -> Path:
    return config.PACKAGE_DIR / "skill_catalog" / "anthropic.json"


def catalog() -> dict[str, Any]:
    global _catalog_cache
    if _catalog_cache is None:
        try:
            data = json.loads(catalog_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        _catalog_cache = data if isinstance(data, dict) else {}
    return _catalog_cache


def skills() -> list[CatalogSkill]:
    out = []
    for name, row in (catalog().get("skills") or {}).items():
        out.append(
            CatalogSkill(
                name=name,
                description=str(row.get("description") or ""),
                triggers=tuple(str(t).lower() for t in row.get("triggers") or ()),
                replaces=tuple(row.get("replaces") or ()),
                files=tuple((str(f[0]), int(f[1]), str(f[2])) for f in row.get("files") or ()),
            )
        )
    return out


def get(name: str) -> CatalogSkill | None:
    return next((s for s in skills() if s.name == name.strip().lower()), None)


def match(user_text: str) -> CatalogSkill | None:
    """Best fitting skill for the request (most trigger words), or None."""
    from magent.core.skills import _trigger_matches

    asked = " ".join(user_text.lower().split())
    best: tuple[int, CatalogSkill] | None = None
    for skill in skills():
        named = re.search(rf"(?<![\w-]){re.escape(skill.name)}(?![\w-])", asked) and "-" in skill.name
        score = (10 if named else 0) + sum(1 for t in skill.triggers if _trigger_matches(t, asked))
        if score and (best is None or score > best[0]):
            best = (score, skill)
    return best[1] if best else None


# --- Approval -----------------------------------------------------------------------------------------


def _approvals_path() -> Path:
    return config.STATE_DIR / "anthropic_skills.json"


def always_approved() -> set[str]:
    try:
        data = json.loads(_approvals_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {str(n) for n in data.get("always") or []} if isinstance(data, dict) else set()


def set_always(name: str, on: bool) -> None:
    with _lock:
        names = always_approved()
        (names.add if on else names.discard)(name)
        path = _approvals_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"always": sorted(names)}, indent=1) + "\n", encoding="utf-8")
    if on:
        _declined.discard(name)


def decline_for_session(name: str) -> None:
    _declined.add(name)


def reset_session() -> None:
    _declined.clear()


def is_approved(name: str) -> bool:
    return config.ANTHROPIC_SKILLS_AUTO_APPROVE or name in always_approved()


# --- Download -----------------------------------------------------------------------------------------


def cache_root() -> Path:
    return config.STATE_DIR / "anthropic-skills" / str(catalog().get("commit") or "unknown")[:12]


def skill_dir(name: str) -> Path:
    return cache_root() / name


def is_downloaded(name: str) -> bool:
    return (skill_dir(name) / _COMPLETE).is_file()


def _safe_rel(rel: str) -> PurePosixPath:
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts or not p.parts or ":" in rel or "\\" in rel:
        raise SkillDownloadError(f"unsafe path in catalog: {rel}")
    return p


def _fetch(client: Any, url: str) -> bytes:
    resp = client.get(url)
    if resp.status_code != 200:
        raise SkillDownloadError(f"{url} answered {resp.status_code}")
    return resp.content


def download(skill: CatalogSkill) -> Path:
    """Download and verify every file of ``skill`` (no-op when already complete). Returns the folder."""
    import httpx

    from magent.security import internet

    target = skill_dir(skill.name)
    if is_downloaded(skill.name):
        return target
    if internet.mode() == "off":
        raise SkillDownloadError("internet is off (private mode)")
    base = str(catalog().get("raw") or "").rstrip("/")
    if not base.startswith("https://raw.githubusercontent.com/"):
        raise SkillDownloadError("catalog has no valid download address")
    rels = [(_safe_rel(rel), size, sha) for rel, size, sha in skill.files]
    tmp = target.with_name(f"{target.name}.part-{os.getpid()}")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        with httpx.Client(timeout=_DOWNLOAD_TIMEOUT, headers={"User-Agent": "mAgent"}, follow_redirects=False) as client:
            with ThreadPoolExecutor(max_workers=8) as pool:
                blobs = list(pool.map(lambda r: _fetch(client, f"{base}/{skill.name}/{r[0].as_posix()}"), rels))
        for (rel, size, sha), data in zip(rels, blobs):
            if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
                raise SkillDownloadError(f"{skill.name}/{rel} does not match mAgent's catalog — not used")
            dest = tmp.joinpath(*rel.parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        (tmp / _COMPLETE).write_text(str(catalog().get("commit") or ""), encoding="utf-8")
        shutil.rmtree(target, ignore_errors=True)
        os.replace(tmp, target)
    except httpx.HTTPError as exc:
        raise SkillDownloadError(f"download failed: {exc}") from exc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    internet.log_event("fetch", f"Anthropic skill {skill.name} ({len(rels)} files)", "allowed")
    return target


def remove_download(name: str) -> None:
    shutil.rmtree(skill_dir(name), ignore_errors=True)


# --- Use in a request ---------------------------------------------------------------------------------


def approval_text(skill: CatalogSkill) -> str:
    cat = catalog()
    lines = [
        f"Use Anthropic skill “{skill.name}” for this request?",
        skill.description[:300] + ("…" if len(skill.description) > 300 else ""),
        "",
        f"From {cat.get('url')} (Apache-2.0), pinned version {str(cat.get('commit'))[:7]}.",
    ]
    if not is_downloaded(skill.name):
        lines.append(
            f"First use downloads {len(skill.files)} files ({max(1, skill.size // 1024)} KB); each is checked "
            "against mAgent's catalog."
        )
    lines += [
        "The skill is instructions the agent follows; it may run the skill's helper scripts (shell commands still ask).",
        "",
        "Yes = this request · Always = use it without asking · No = not in this session",
    ]
    return "\n".join(lines)


def _ask(ui: Any, skill: CatalogSkill) -> str:
    """"once" | "always" | "cancel" — UIs without a three-way dialog fall back to yes/no."""
    reason = approval_text(skill)
    if hasattr(ui, "confirm_skill_use"):
        return ui.confirm_skill_use(reason)
    if hasattr(ui, "confirm_action"):
        return "once" if ui.confirm_action(reason) else "cancel"
    return "cancel"


def body_for_request(skill: CatalogSkill) -> str:
    folder = skill_dir(skill.name)
    text = (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            text = text[end + 4 :]
    body = text.strip()
    if len(body) > MAX_BODY_CHARS:
        shown = body[:MAX_BODY_CHARS].rsplit("\n", 1)[0]
        line = shown.count("\n") + 1
        body = (
            f"{shown}\n\n… (cut here — when you need the rest, read_file {folder / 'SKILL.md'} "
            f"with start_line {line + 1})"
        )
    return (
        f"# Skill: {skill.name} (Anthropic, approved by the user)\n"
        f"Skill folder: {folder}\n"
        "- Files this skill mentions (scripts/, reference .md files, templates) are in that folder: read them with "
        "their full path; run its scripts with the full path, from the workspace.\n"
        "- It was written for Claude's own sandbox: packages it calls preinstalled may need installing here "
        "(that asks the user). Skip parts that do not fit this project or mAgent's tools.\n\n"
        + body
    )


def offer_for_request(
    user_text: str,
    *,
    ui: Any,
    autonomous: bool = False,
    read_grants: set[Path] | None = None,
) -> tuple[str, CatalogSkill | None]:
    """(text to add to the request, skill used). Asks the user unless the skill is already approved."""
    if not config.ANTHROPIC_SKILLS:
        return "", None
    skill = match(user_text)
    if skill is None or skill.name in _declined:
        return "", None
    note = getattr(ui, "activity_note", lambda _t: None)
    if not is_approved(skill.name):
        if autonomous:
            return "", None  # nobody to ask; "Always" skills still work
        choice = _ask(ui, skill)
        if choice not in ("once", "always"):
            decline_for_session(skill.name)
            note(f"Anthropic skill {skill.name} not used (asks again next session).")
            return "", None
        if choice == "always":
            set_always(skill.name, True)
    try:
        if not is_downloaded(skill.name):
            note(f"Downloading Anthropic skill {skill.name} ({len(skill.files)} files)…")
        folder = download(skill)
        body = body_for_request(skill)
    except (SkillDownloadError, OSError) as exc:
        note(f"Anthropic skill {skill.name} not available: {exc}")
        return "", None
    if read_grants is not None:
        read_grants.add(folder.resolve())
    note(f"Anthropic skill for this task: {skill.name}")
    return body, skill
