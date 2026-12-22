# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local coding agent — See LICENSE.

"""Detect local image file paths in user messages and import them for the vision bridge."""

from __future__ import annotations

import re
from pathlib import Path

from magent.core.vision import _ALLOWED_SUFFIX, attachments_dir, import_image_file

_EXT_ALT = "(?:" + "|".join(re.escape(s) for s in sorted(_ALLOWED_SUFFIX)) + ")"

# Quoted Windows paths (spaces OK): "C:\Users\...\Screenshot 2026-11-24.png"
_QUOTED_WIN_IMAGE = re.compile(
    rf'["\']([A-Za-z]:[^"\']+{_EXT_ALT})["\']',
    re.IGNORECASE,
)

# Quoted POSIX / macOS / Linux: "/Users/me/shot.png", "~/Desktop/x.webp"
_QUOTED_POSIX_IMAGE = re.compile(
    rf'["\']((?:~|/)[^"\']+{_EXT_ALT})["\']',
    re.IGNORECASE,
)

# Unquoted C:\path\file.png (no spaces in path)
_UNQUOTED_WIN_IMAGE = re.compile(
    rf"(?<![\w.])([A-Za-z]:[\\/][^\s\"'<>|]+{_EXT_ALT})\b",
    re.IGNORECASE,
)

# Unquoted absolute Unix path (no spaces)
_UNQUOTED_POSIX_IMAGE = re.compile(
    rf"(?<![\w.])(/[^\s\"'<>|]+{_EXT_ALT})\b",
    re.IGNORECASE,
)

# Relative paths refs/mock.png (resolved under workspace)
_REL_IMAGE = re.compile(
    rf"(?<![\w./\\])([\w][\w./\\-]*{_EXT_ALT})\b",
    re.IGNORECASE,
)


def _normalize_candidate(raw: str) -> Path:
    return Path(raw.strip().strip('"').strip("'")).expanduser()


def extract_image_path_strings(text: str) -> list[str]:
    """Return de-duplicated path strings found in ``text`` (order preserved)."""
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for pat in (
        _QUOTED_WIN_IMAGE,
        _QUOTED_POSIX_IMAGE,
        _UNQUOTED_WIN_IMAGE,
        _UNQUOTED_POSIX_IMAGE,
        _REL_IMAGE,
    ):
        for m in pat.finditer(text):
            s = m.group(1)
            key = s.lower()
            if key not in seen:
                seen.add(key)
                found.append(s)
    return _drop_subpath_duplicates(found)


def _drop_subpath_duplicates(paths: list[str]) -> list[str]:
    """Keep full paths when a short relative suffix was also matched."""
    out: list[str] = []
    for s in paths:
        if any(s != other and s in other for other in paths):
            continue
        out.append(s)
    return out


def _names_already_linked(linked: list[Path] | None) -> set[str]:
    if not linked:
        return set()
    return {p.name.lower() for p in linked if p.name}


def resolve_user_image_paths(
    workspace: Path,
    text: str,
    *,
    linked_paths: list[Path] | None = None,
) -> tuple[list[Path], list[str]]:
    """
    Import images referenced in ``text`` into workspace attachments.
    ``linked_paths`` are images already attached (F2 / pending_images) — same
    filename in the prompt must not be resolved as a missing workspace file.
    Returns (imported_paths, error_messages).
    """
    imported: list[Path] = []
    errors: list[str] = []
    skip_names = _names_already_linked(linked_paths)
    linked_resolved = {p.resolve() for p in (linked_paths or [])}
    att_dir = attachments_dir(workspace)
    seen: set[Path] = set(linked_resolved)

    for raw in extract_image_path_strings(text):
        base_name = Path(raw).name.lower()
        if base_name in skip_names:
            continue
        candidate = _normalize_candidate(raw)
        if not candidate.is_absolute():
            att_file = (att_dir / candidate.name).resolve()
            if att_file.is_file():
                if att_file not in seen:
                    imported.append(att_file)
                    seen.add(att_file)
                continue
            candidate = (workspace.resolve() / candidate).resolve()
        if candidate.is_file() and candidate.parent.resolve() == att_dir.resolve():
            if candidate.resolve() not in seen:
                imported.append(candidate)
                seen.add(candidate.resolve())
            continue
        dest, err = import_image_file(workspace, candidate)
        if err:
            errors.append(f"{raw}: {err}")
            continue
        assert dest is not None
        resolved = dest.resolve()
        if resolved not in seen:
            imported.append(dest)
            seen.add(resolved)
    return imported, errors


def augment_user_text_with_image_markers(user_text: str, paths: list[Path]) -> str:
    """Prefix [screenshot name] markers so vision intent matches clipboard attach."""
    if not paths:
        return user_text
    markers: list[str] = []
    for p in paths:
        marker = f"[screenshot {p.name}]"
        if marker in user_text or p.name in user_text:
            continue
        markers.append(marker)
    if not markers:
        return user_text
    prefix = " ".join(markers) + " "
    return prefix + user_text