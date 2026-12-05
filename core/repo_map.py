# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Lightweight repo map (Aider-inspired): rank files + symbol outlines for small context windows."""

from __future__ import annotations

import ast
import os
import re
from collections import defaultdict
from pathlib import Path

from tools.outline import (
    _CSS_RULE,
    _HTML_CLASS,
    _HTML_ID,
    _HTML_TAG,
    _JS_DECL,
)

_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".local-agent", "dist", "build"}
_CODE_SUFFIXES = {
    ".html",
    ".htm",
    ".css",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".mjs",
    ".cjs",
    ".py",
    ".vue",
    ".svelte",
}
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_\-]{2,}")


def _rel(workspace: Path, fp: Path) -> str:
    try:
        return fp.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return fp.name


def collect_source_files(workspace: Path, *, scan_cap: int = 400) -> list[Path]:
    root = workspace.resolve()
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if len(out) >= scan_cap:
                return out
            fp = Path(dirpath) / name
            if fp.suffix.lower() not in _CODE_SUFFIXES:
                continue
            try:
                fp.resolve().relative_to(root)
            except (ValueError, OSError):
                continue
            out.append(fp)
    return out


def extract_symbols(text: str, suffix: str) -> list[str]:
    symbols: list[str] = []
    suf = suffix.lower()
    if suf in (".html", ".htm"):
        for m in _HTML_ID.finditer(text):
            symbols.append(f"id:{m.group(1)}")
        for m in _HTML_TAG.finditer(text):
            symbols.append(f"<{m.group(1).lower()}>")
    elif suf == ".css":
        seen: set[str] = set()
        for line in text.splitlines():
            m = _CSS_RULE.match(line)
            if m:
                sel = m.group(1).strip()
                if sel not in seen:
                    seen.add(sel)
                    symbols.append(sel)
                if len(symbols) >= 40:
                    break
    elif suf in (".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs"):
        for m in _JS_DECL.finditer(text):
            name = next((g for g in m.groups() if g), None)
            if name:
                symbols.append(name)
            if len(symbols) >= 40:
                break
    elif suf == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return symbols
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                symbols.append(f"def {node.name}")
            elif isinstance(node, ast.ClassDef):
                symbols.append(f"class {node.name}")
            if len(symbols) >= 40:
                break
    return symbols[:40]


def _query_tokens(user_text: str, query: str | None) -> set[str]:
    blob = f"{user_text} {query or ''}".lower()
    return {w.lower() for w in _WORD.findall(blob)}


def score_files(
    workspace: Path,
    files: list[Path],
    *,
    user_text: str,
    query: str | None = None,
) -> dict[str, float]:
    tokens = _query_tokens(user_text, query)
    user_l = user_text.lower()
    scores: dict[str, float] = defaultdict(float)
    symbol_to_files: dict[str, list[str]] = defaultdict(list)
    file_symbols: dict[str, list[str]] = {}

    for fp in files:
        rel = _rel(workspace, fp)
        rel_l = rel.lower()
        if rel_l in user_l or fp.name.lower() in user_l:
            scores[rel] += 24.0
        for part in rel.replace("\\", "/").split("/"):
            if part and part.lower() in tokens:
                scores[rel] += 4.0
        try:
            text = fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        syms = extract_symbols(text, fp.suffix)
        file_symbols[rel] = syms
        for sym in syms:
            key = sym.split()[-1] if sym.startswith(("def ", "class ", "id:")) else sym
            key = key.removeprefix("id:")
            symbol_to_files[key.lower()].append(rel)
            if key.lower() in tokens or key.lower() in user_l:
                scores[rel] += 8.0
        for tok in tokens:
            if len(tok) >= 4 and tok in text.lower():
                scores[rel] += 1.5

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    if not ranked:
        for fp in files[:20]:
            scores[_rel(workspace, fp)] += 0.5
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)

    top_rels = {r for r, _ in ranked[:15]}
    for rel in list(top_rels):
        for sym in file_symbols.get(rel, []):
            key = sym.split()[-1].lower().removeprefix("id:")
            for other in symbol_to_files.get(key, []):
                if other != rel:
                    scores[other] += 2.0

    return dict(scores)


def build_repo_map_text(
    workspace: Path,
    *,
    user_text: str = "",
    query: str | None = None,
    max_files: int = 12,
    max_chars: int = 5500,
) -> str:
    files = collect_source_files(workspace)
    if not files:
        return "(no source files found in workspace)"
    scores = score_files(workspace, files, user_text=user_text, query=query)
    ranked = sorted(
        ((rel, sc) for rel, sc in scores.items()),
        key=lambda kv: (kv[1], kv[0]),
        reverse=True,
    )[: max(1, max_files)]

    lines: list[str] = [
        "# repo_map (ranked — use read_file / read_block on paths you need)",
    ]
    if query:
        lines.append(f"# query: {query.strip()[:120]}")
    lines.append(f"# workspace files scanned: {len(files)}")
    lines.append("")

    for rel, sc in ranked:
        fp = workspace / rel
        if not fp.is_file():
            continue
        try:
            text = fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        syms = extract_symbols(text, fp.suffix)
        lines.append(f"## {rel}  (score={sc:.0f})")
        if syms:
            sample = syms[:14]
            lines.append("  symbols: " + ", ".join(sample))
            if len(syms) > len(sample):
                lines.append(f"  … +{len(syms) - len(sample)} more")
        else:
            lines.append("  symbols: (none — use outline_file)")
        lines.append("")
        body = "\n".join(lines)
        if len(body) >= max_chars:
            lines = lines[:-2]
            lines.append("… (truncated — call repo_map with a narrower query)")
            break

    out = "\n".join(lines).strip()
    if len(out) > max_chars:
        out = out[: max_chars - 40].rstrip() + "\n… (char cap)"
    return out