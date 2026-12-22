# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Find symbol references across the workspace (word boundaries + web/CSS patterns)."""

from __future__ import annotations

import os
import re
from collections import defaultdict
from collections.abc import Collection
from pathlib import Path

from magent.config import PermissionMode
from magent.security.protected_paths import protected_path_reason
from magent.security.workspace_guard import is_readable_path, read_path_label, resolve_for_read
from magent.tools.filesystem import MAX_READ_BYTES, TextReadFailure, read_workspace_text_file

_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".local-agent", ".pytest_cache"}
_SKIP_SUFFIX = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".zip",
    ".exe",
    ".dll",
    ".safetensors",
    ".woff",
    ".woff2",
}
_MAX_FILES = 800
_DEFAULT_CAP = 60


def _line_matches(symbol: str, line: str, patterns: list[re.Pattern[str]]) -> bool:
    if any(p.search(line) for p in patterns):
        return True
    escaped = re.escape(symbol)
    return re.search(rf"(?<![\w$]){escaped}(?![\w$])", line) is not None


def _patterns_for_symbol(symbol: str) -> list[re.Pattern[str]]:
    esc = re.escape(symbol)
    return [
        re.compile(rf"(?<![\w$]){esc}(?![\w$])"),
        re.compile(rf'class\s*=\s*["\'][^"\']*\b{esc}\b', re.I),
        re.compile(rf"classList\.(?:add|remove|toggle|contains)\s*\(\s*['\"]{esc}['\"]", re.I),
        re.compile(rf"querySelector(?:All)?\s*\(\s*['\"]\.{esc}['\"]", re.I),
        re.compile(rf"#\s*{esc}\b"),
        re.compile(rf"getElementById\s*\(\s*['\"]{esc}['\"]", re.I),
        re.compile(rf'\bid\s*=\s*["\']{esc}["\']', re.I),
    ]


def tool_find_references(
    workspace: Path,
    symbol: str,
    path: str = ".",
    *,
    permission: PermissionMode = PermissionMode.EDIT,
    max_matches: int = _DEFAULT_CAP,
    read_grants: Collection[Path] = (),
) -> dict:
    _ = permission
    sym = (symbol or "").strip()
    if not sym:
        return {"success": False, "error": "symbol is required"}
    if len(sym) > 120:
        return {"success": False, "error": "symbol too long"}
    try:
        root = resolve_for_read(workspace, path, read_grants)
    except PermissionError as e:
        return {"success": False, "error": str(e)}
    if not root.exists():
        return {"success": False, "error": "path does not exist under workspace"}
    search_root = root if root.is_dir() else root.parent
    cap = max(1, min(int(max_matches), 120))
    patterns = _patterns_for_symbol(sym)
    ws_root = workspace.resolve()
    grouped: dict[str, list[dict[str, object]]] = defaultdict(list)
    total = 0
    files_scanned = 0

    for dirpath, dirnames, filenames in os.walk(search_root):
        if files_scanned >= _MAX_FILES or total >= cap:
            break
        dirnames[:] = [
            d
            for d in dirnames
            if d not in _SKIP_DIRS and not (Path(dirpath) / d).is_symlink()
        ]
        for name in filenames:
            if total >= cap or files_scanned >= _MAX_FILES:
                break
            fp = Path(dirpath) / name
            if fp.suffix.lower() in _SKIP_SUFFIX or fp.is_symlink():
                continue
            try:
                resolved = fp.resolve()
            except OSError:
                continue
            if not is_readable_path(workspace, resolved, read_grants):
                continue
            rel = read_path_label(workspace, resolved)
            if not resolved.is_relative_to(ws_root) and protected_path_reason(rel):
                continue
            try:
                if fp.stat().st_size > MAX_READ_BYTES:
                    continue
                dec = read_workspace_text_file(fp)
                if isinstance(dec, TextReadFailure):
                    continue
                text = dec.text
            except OSError:
                continue
            files_scanned += 1
            for lineno, line in enumerate(text.splitlines(), start=1):
                if total >= cap:
                    break
                if not _line_matches(sym, line, patterns):
                    continue
                grouped[rel].append(
                    {"line": lineno, "text": line.strip()[:240]},
                )
                total += 1

    references = [
        {"file": fname, "hits": hits}
        for fname, hits in sorted(grouped.items(), key=lambda x: x[0].lower())
    ]
    return {
        "success": True,
        "symbol": sym,
        "match_count": total,
        "files_scanned": files_scanned,
        "truncated": total >= cap,
        "references": references,
    }