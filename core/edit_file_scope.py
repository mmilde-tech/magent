# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Parse and enforce user limits like “css only”, “only scripts.js”, “do not touch html”."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from core.intent_signals import paths_in_message, user_has_edit_intent, user_message_part, user_read_only_intent

_SCOPE_TAG = "[mAgent file scope]"

_TYPE_TO_SUFFIXES: dict[str, frozenset[str]] = {
    "css": frozenset({".css", ".scss"}),
    "stylesheet": frozenset({".css", ".scss"}),
    "stylesheets": frozenset({".css", ".scss"}),
    "scss": frozenset({".scss"}),
    "sass": frozenset({".scss"}),
    "js": frozenset({".js", ".mjs", ".cjs"}),
    "javascript": frozenset({".js", ".mjs", ".cjs"}),
    "html": frozenset({".html", ".htm"}),
    "htm": frozenset({".html", ".htm"}),
    "python": frozenset({".py"}),
    "py": frozenset({".py"}),
    "ts": frozenset({".ts"}),
    "typescript": frozenset({".ts", ".tsx"}),
    "tsx": frozenset({".tsx", ".ts"}),
    "jsx": frozenset({".jsx", ".js"}),
    "json": frozenset({".json"}),
    "md": frozenset({".md", ".markdown"}),
    "markdown": frozenset({".md", ".markdown"}),
}

_ONLY_TYPE = re.compile(
    r"(?iu)\b(?:"
    r"(?:work\s+)?only\s+(?:on\s+)?(?:the\s+)?|just\s+)({types})(?:\s+files?)?\b".format(
        types="|".join(re.escape(k) for k in sorted(_TYPE_TO_SUFFIXES, key=len, reverse=True))
    )
)

# Do not treat "index.html only …" / "file.js only …" as "html only" / "js only".
_TYPE_ONLY_TRAILING = re.compile(
    r"(?iu)(?<![.\w/\\-])({types})\s+only\b".format(
        types="|".join(re.escape(k) for k in sorted(_TYPE_TO_SUFFIXES, key=len, reverse=True))
    )
)

_FORBID_TYPE = re.compile(
    r"(?iu)\b(?:do\s+not|don't|never|no)\s+(?:touch|edit|change|modify|open)\s+(?:the\s+)?"
    r"(html|htm|css|stylesheet|javascript|js|python|py|typescript|ts)\b"
)

# "no css-only …" is meta (do not scope), not "do not edit css".
_NO_TYPE = re.compile(
    r"(?iu)\bno\s+(html|htm|css|javascript|js|python|py|ts|tsx|jsx)(?!-only)\b"
)

_ONLY_NAMED_FILE = re.compile(
    r"(?iu)\bonly\s+"
    r"(?:edit|change|touch|update|modify|fix|work\s+on)\s+"
    r"([\w][\w./\\-]*\.\w+)",
)

_ONLY_PATHS_LIST = re.compile(
    r"(?iu)\bonly\s+"
    r"(?:these\s+files?|files?|paths?)\s*:\s*([^\n.]+)",
)


@dataclass(frozen=True)
class UserEditFileScope:
    """What the user allowed for writes this turn."""

    active: bool = False
    allowed_suffixes: frozenset[str] = field(default_factory=frozenset)
    forbidden_suffixes: frozenset[str] = field(default_factory=frozenset)
    allowed_paths: frozenset[str] = field(default_factory=frozenset)
    summary: str = ""


def _collect_types(text: str) -> tuple[frozenset[str], frozenset[str]]:
    allowed: set[str] = set()
    forbidden: set[str] = set()
    part = user_message_part(text)
    for m in _ONLY_TYPE.finditer(part):
        key = m.group(1).lower()
        allowed |= _TYPE_TO_SUFFIXES.get(key, frozenset())
    for m in _TYPE_ONLY_TRAILING.finditer(part):
        key = m.group(1).lower()
        allowed |= _TYPE_TO_SUFFIXES.get(key, frozenset())
    for m in _FORBID_TYPE.finditer(part):
        key = m.group(1).lower()
        if key in ("html", "htm"):
            forbidden |= _TYPE_TO_SUFFIXES["html"]
        elif key in ("css", "stylesheet"):
            forbidden |= _TYPE_TO_SUFFIXES["css"]
        elif key in ("javascript", "js"):
            forbidden |= _TYPE_TO_SUFFIXES["js"]
        elif key in ("python", "py"):
            forbidden |= _TYPE_TO_SUFFIXES["py"]
        elif key in ("typescript", "ts"):
            forbidden |= _TYPE_TO_SUFFIXES["ts"]
    for m in _NO_TYPE.finditer(part):
        key = m.group(1).lower()
        suf = _TYPE_TO_SUFFIXES.get(key)
        if suf:
            forbidden |= suf
    return frozenset(allowed), frozenset(forbidden)


def _collect_named_paths(text: str, workspace: Path | None) -> frozenset[str]:
    part = user_message_part(text)
    paths: set[str] = set()
    for m in _ONLY_NAMED_FILE.finditer(part):
        raw = m.group(1).replace("\\", "/").lstrip("./")
        if ".." not in raw:
            paths.add(raw)
    for m in _ONLY_PATHS_LIST.finditer(part):
        chunk = m.group(1)
        for tok in re.split(r"[,;\s]+", chunk):
            tok = tok.strip().strip('"').strip("'")
            if re.search(r"\.\w+$", tok) and ".." not in tok:
                paths.add(tok.replace("\\", "/"))
    if re.search(r"(?iu)\bonly\s+(?:the\s+)?files?\s+(?:i\s+)?named\b", part):
        for rel in paths_in_message(part, workspace=workspace):
            paths.add(rel.replace("\\", "/"))
    return frozenset(paths)


def parse_user_edit_file_scope(
    user_text: str,
    workspace: Path | None = None,
) -> UserEditFileScope:
    if not user_text or user_read_only_intent(user_text, workspace):
        return UserEditFileScope()
    if not user_has_edit_intent(user_text, workspace):
        return UserEditFileScope()
    allowed_suf, forbidden_suf = _collect_types(user_text)
    allowed_paths = _collect_named_paths(user_text, workspace)
    if not allowed_suf and not forbidden_suf and not allowed_paths:
        return UserEditFileScope()
    bits: list[str] = []
    if allowed_paths:
        bits.append("paths: " + ", ".join(sorted(allowed_paths)))
    if allowed_suf:
        bits.append("suffixes: " + ", ".join(sorted(allowed_suf)))
    if forbidden_suf:
        bits.append("forbidden: " + ", ".join(sorted(forbidden_suf)))
    return UserEditFileScope(
        active=True,
        allowed_suffixes=allowed_suf,
        forbidden_suffixes=forbidden_suf,
        allowed_paths=allowed_paths,
        summary="; ".join(bits),
    )


def user_edit_file_scope_turn(user_text: str, workspace: Path | None = None) -> bool:
    return parse_user_edit_file_scope(user_text, workspace).active


def path_allowed_by_edit_scope(rel_path: str, scope: UserEditFileScope) -> bool:
    if not scope.active or not rel_path.strip():
        return True
    norm = rel_path.replace("\\", "/").lstrip("./")
    p = PurePosixPath(norm)
    suf = p.suffix.lower()
    if scope.allowed_paths:
        allowed = {x.replace("\\", "/").lower() for x in scope.allowed_paths}
        name_l = p.name.lower()
        norm_l = norm.lower()
        if norm_l in allowed or name_l in allowed:
            return True
        for a in allowed:
            if norm_l.endswith("/" + a) or a.endswith("/" + name_l):
                return True
        return False
    if suf in scope.forbidden_suffixes:
        return False
    if scope.allowed_suffixes:
        return suf in scope.allowed_suffixes
    return True


def edit_scope_block_message(name: str, rel_path: str, scope: UserEditFileScope) -> str:
    limit = scope.summary or "user file scope"
    return (
        f"This turn is file-scoped ({limit}) — cannot {name} on {rel_path!r}. "
        "Use only the file types or paths the user named."
    )


def edit_file_scope_user_suffix(scope: UserEditFileScope, user_text: str) -> str:
    if not scope.active or _SCOPE_TAG in user_text:
        return ""
    lines = [
        "\n\n---\n",
        _SCOPE_TAG,
        f" User limited writes this turn ({scope.summary}).",
        "• Applies to this message only — prior turns are not file-scoped.",
        "• edit_file / apply_patch / write_file only on allowed paths or extensions.",
        "• Do not open unrelated files; prefer search/read only on allowed files.",
        "• validate_syntax on files you change, then finish.",
    ]
    if scope.forbidden_suffixes & {".html", ".htm"}:
        lines.append(
            "• Markup/DOM issues: fix with CSS/JS selectors the user allowed — not HTML unless listed."
        )
    return "\n".join(lines)


# Backward-compatible names
def user_css_only_scope(user_text: str, workspace: Path | None = None) -> bool:
    scope = parse_user_edit_file_scope(user_text, workspace)
    if not scope.active:
        return False
    if scope.allowed_paths and not scope.allowed_suffixes:
        return all(p.lower().endswith((".css", ".scss")) for p in scope.allowed_paths)
    return bool(scope.allowed_suffixes) and scope.allowed_suffixes <= frozenset({".css", ".scss"})


def css_only_allows_path(rel_path: str) -> bool:
    return path_allowed_by_edit_scope(
        rel_path,
        UserEditFileScope(active=True, allowed_suffixes=frozenset({".css", ".scss"})),
    )