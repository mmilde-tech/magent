# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Lightweight file outline (no LSP) — structure hints for the model."""

from __future__ import annotations

import re
from collections.abc import Collection
from pathlib import Path

from magent.security.workspace_guard import resolve_for_read
from magent.tools.file_outline import file_symbols

_HTML_ID = re.compile(r"""\bid\s*=\s*["']([^"']+)["']""", re.I)
_HTML_CLASS = re.compile(r"""\bclass\s*=\s*["']([^"']+)["']""", re.I)
_HTML_TAG = re.compile(r"<(section|main|header|footer|nav|article|aside|form)\b[^>]*>", re.I)
_CSS_RULE = re.compile(r"^\s*([.#][\w-]+|\w[\w-]*)\s*[,\{]")
_JS_DECL = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?function\s+(\w+)|"
    r"^\s*(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?\(|"
    r"^\s*class\s+(\w+)",
    re.M,
)


def tool_outline_file(
    workspace: Path, path: str, *, read_grants: Collection[Path] = ()
) -> dict:
    try:
        target = resolve_for_read(workspace, path, read_grants)
    except PermissionError as e:
        return {"success": False, "error": str(e)}
    if not target.is_file():
        return {"success": False, "error": f"Not a file: {path}"}
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return {"success": False, "error": str(e)}
    suffix = target.suffix.lower()
    outline: list[str] = []
    symbols = [s.label() for s in file_symbols(text, suffix)]
    if symbols and suffix not in (".html", ".htm"):
        outline = symbols[:120]
    elif suffix in (".html", ".htm"):
        for m in _HTML_TAG.finditer(text):
            outline.append(f"<{m.group(1).lower()}> …")
        ids = sorted({g for g in _HTML_ID.findall(text)})[:40]
        classes = sorted({c.split()[0] for c in _HTML_CLASS.findall(text) if c.strip()})[:40]
        if ids:
            outline.append("ids: " + ", ".join(ids))
        functions = [s for s in symbols if " #" not in s]
        if functions:
            outline.append("script (lines, name): " + ", ".join(functions[:60]))
        if classes:
            outline.append("classes (sample): " + ", ".join(classes))
    else:
        outline.append("No functions, classes, or rules found — use read_file.")
    return {
        "success": True,
        "path": path,
        "outline": outline[:120],
        "line_count": text.count("\n") + (1 if text else 0),
    }