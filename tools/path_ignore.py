# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Lightweight .gitignore matching for workspace walks (search, find_references)."""

from __future__ import annotations

import fnmatch
from pathlib import Path

_DEFAULT_SKIP = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".local-agent",
    ".pytest_cache",
    ".ruff_cache",
}


def _parse_gitignore_lines(text: str) -> list[tuple[str, bool]]:
    """Return (pattern, is_dir_only) rules from a .gitignore body."""
    rules: list[tuple[str, bool]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("!"):
            continue
        dir_only = line.endswith("/")
        pat = line.rstrip("/")
        rules.append((pat, dir_only))
    return rules


def load_gitignore_rules(workspace: Path) -> list[tuple[str, bool]]:
    rules: list[tuple[str, bool]] = []
    gi = workspace / ".gitignore"
    if gi.is_file():
        try:
            rules.extend(_parse_gitignore_lines(gi.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            pass
    return rules


def rel_posix(path: Path, workspace: Path) -> str:
    return str(path.relative_to(workspace.resolve())).replace("\\", "/")


def path_matches_gitignore(rel_posix_path: str, rules: list[tuple[str, bool]], *, is_dir: bool) -> bool:
    rel = rel_posix_path.replace("\\", "/").lstrip("./")
    name = rel.rsplit("/", 1)[-1]
    for pat, dir_only in rules:
        if dir_only and not is_dir:
            continue
        if "/" in pat:
            if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel, pat + "/**"):
                return True
        else:
            if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(rel, "**/" + pat):
                return True
            if is_dir and fnmatch.fnmatch(name, pat):
                return True
    return False


def should_skip_walk_dir(dir_name: str, parent_rel: str, rules: list[tuple[str, bool]]) -> bool:
    if dir_name in _DEFAULT_SKIP:
        return True
    rel = f"{parent_rel}/{dir_name}".strip("/") if parent_rel else dir_name
    return path_matches_gitignore(rel, rules, is_dir=True)


def should_skip_file(rel_posix_path: str, rules: list[tuple[str, bool]]) -> bool:
    return path_matches_gitignore(rel_posix_path, rules, is_dir=False)