# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Lightweight file outline (no LSP) — structure hints for the model."""

from __future__ import annotations

import re
from collections.abc import Collection
from pathlib import Path

from security.workspace_guard import resolve_for_read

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
    if suffix in (".html", ".htm"):
        for m in _HTML_TAG.finditer(text):
            outline.append(f"<{m.group(1).lower()}> …")
        ids = sorted({g for g in _HTML_ID.findall(text)})[:40]
        classes = sorted({c.split()[0] for c in _HTML_CLASS.findall(text) if c.strip()})[:40]
        if ids:
            outline.append("ids: " + ", ".join(ids))
        if classes:
            outline.append("classes (sample): " + ", ".join(classes))
    elif suffix == ".css":
        seen: set[str] = set()
        for line in text.splitlines():
            m = _CSS_RULE.match(line)
            if m:
                sel = m.group(1).strip()
                if sel not in seen:
                    seen.add(sel)
                    outline.append(sel)
                if len(outline) >= 60:
                    break
    elif suffix in (".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs"):
        for m in _JS_DECL.finditer(text):
            name = next((g for g in m.groups() if g), None)
            if name:
                outline.append(f"decl: {name}")
            if len(outline) >= 60:
                break
    else:
        outline.append("No outline rules for this extension — use read_file.")
    return {
        "success": True,
        "path": path,
        "outline": outline[:80],
        "line_count": text.count("\n") + (1 if text else 0),
    }