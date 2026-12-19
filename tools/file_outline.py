# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Where each function, class, or rule of a file starts and ends."""

from __future__ import annotations

import ast
import re
import warnings
from dataclasses import dataclass
from pathlib import Path

from tools.block_resolve import BlockSpan, _brace_span, _brace_span_js_aware, resolve_block_span

_JS_SUFFIXES = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte")
_JS_TOP = re.compile(
    r"^([ \t]*)(?:export\s+)?(?:default\s+)?(?:async\s+)?"
    r"(?:function\s*\*?\s*(\w+)|(?:abstract\s+)?class\s+(\w+)|(?:interface|enum)\s+(\w+)|"
    r"(?:const|let|var)\s+(\w+)\s*(?::[^=]+)?=\s*(.*))"
)
_JS_METHOD = re.compile(
    r"^[ \t]+(?:(?:static|async|get|set|public|private|protected)\s+)*#?(\w+)\s*\([^)]*\)\s*(?::[^{]+)?\{"
)
_NOT_METHODS = {"if", "for", "while", "switch", "catch", "function", "return", "with"}
_FUNCTION_VALUE = re.compile(r"(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|\w+\s*=>)")
_CSS_HEAD = re.compile(r"^\s*([^\s{}/*@;][^{};]*?)\s*\{")
_HTML_ID = re.compile(r"""\bid\s*=\s*["']([^"']+)["']""", re.I)
_GENERIC = re.compile(
    r"^[ \t]*(?:(?:pub(?:\([^)]*\))?|public|private|protected|internal|static|final|abstract|"
    r"sealed|open|override|async|export|partial|data)\s+)*"
    r"(?:class|interface|struct|enum|trait|type|record|object|module|protocol|"
    r"func(?:\s*\([^)]*\))?|fn|fun|function|def)\s+(?:self\.)?([A-Za-z_]\w*)"
)
_GENERIC_SUFFIXES = {
    ".go", ".rs", ".java", ".kt", ".cs", ".php", ".rb", ".swift", ".c", ".h", ".cc", ".cpp", ".hpp",
}


@dataclass(frozen=True)
class Symbol:
    name: str
    start: int
    end: int

    def label(self) -> str:
        span = f"{self.start}-{self.end}" if self.end > self.start else str(self.start)
        return f"{span} {self.name}"


def file_symbols(text: str, suffix: str) -> list[Symbol]:
    """Symbols in file order with 1-based inclusive line ranges; [] when the type is unknown."""
    suffix = suffix.lower()
    lines = text.replace("\r\n", "\n").split("\n")
    if suffix == ".py":
        return _python(text)
    if suffix in _JS_SUFFIXES:
        return _javascript(lines)
    if suffix in (".css", ".scss"):
        out = []
        for i, line in enumerate(lines, 1):
            if m := _CSS_HEAD.match(line):
                span = _brace_span(lines, i)
                out.append(Symbol(" ".join(m.group(1).split())[:60], i, span[1] if span else i))
        return out
    if suffix in (".html", ".htm"):
        ids = [
            Symbol(f"#{name}", i, i) for i, line in enumerate(lines, 1) for name in _HTML_ID.findall(line)
        ]
        return sorted(ids + _javascript(lines, functions_only=True), key=lambda s: s.start)
    if suffix in _GENERIC_SUFFIXES:
        starts = [(m.group(1), i) for i, line in enumerate(lines, 1) if (m := _GENERIC.match(line))]
        return [
            Symbol(name, at, (starts[n + 1][1] - 1) if n + 1 < len(starts) else len(lines))
            for n, (name, at) in enumerate(starts)
        ]
    return []


def _python(text: str) -> list[Symbol]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    out: list[Symbol] = []
    funcs = (ast.FunctionDef, ast.AsyncFunctionDef)
    for node in tree.body:
        if isinstance(node, (*funcs, ast.ClassDef)):
            out.append(Symbol(node.name, node.lineno, node.end_lineno or node.lineno))
        if isinstance(node, ast.ClassDef):
            out += [
                Symbol(f"{node.name}.{m.name}", m.lineno, m.end_lineno or m.lineno)
                for m in node.body
                if isinstance(m, funcs)
            ]
    return out


def _javascript(lines: list[str], *, functions_only: bool = False) -> list[Symbol]:
    found: list[tuple[int, str, int, bool, str]] = []  # indent, name, line, is_class, value
    for i, line in enumerate(lines, 1):
        m = _JS_TOP.match(line)
        if not m:
            continue
        func, cls, typ, var, value = m.group(2, 3, 4, 5, 6)
        if var and not _FUNCTION_VALUE.match(value or "") and (
            functions_only or (value or "").rstrip()[-1:] not in ("{", "[", "(")
        ):
            continue  # a plain value, not something to navigate to
        name = func or cls or typ or var
        found.append((len(m.group(1).expandtabs(4)), name, i, bool(cls), value or ""))
    # Code wrapped in an IIFE or a ready handler has no declaration at column 0.
    base = min((f[0] for f in found), default=0)
    top = [f for f in found if f[0] == base]
    out: list[Symbol] = []
    for n, (_indent, name, at, is_class, value) in enumerate(top):
        limit = top[n + 1][2] - 1 if n + 1 < len(top) else len(lines)
        opens = next((j for j in range(at, min(at + 3, limit) + 1) if "{" in lines[j - 1]), None)
        one_liner = bool(value) and value.rstrip().endswith(";")
        span = None if one_liner or opens is None else _brace_span_js_aware(lines, opens)
        # A quote or brace inside a regex can confuse the count; the next declaration bounds it.
        end = at if one_liner else min(span[1], limit) if span else limit
        out.append(Symbol(name, at, max(at, end)))
        if is_class:
            for j in range(at + 1, end + 1):
                mm = _JS_METHOD.match(lines[j - 1])
                if mm and mm.group(1) not in _NOT_METHODS:
                    body = _brace_span_js_aware(lines, j)
                    out.append(Symbol(f"{name}.{mm.group(1)}", j, min(body[1], end) if body else j))
    return out


def find_symbol(text: str, path: str, symbol: str) -> Symbol | None:
    """Range of a function, class, Class.method, CSS selector, or #html-id."""
    wanted = symbol.strip().removesuffix("()").strip()
    if not wanted:
        return None
    suffix = Path(path).suffix.lower()
    if suffix in (".html", ".htm") and wanted.startswith("#"):
        span = resolve_block_span(text, path, wanted)
        return Symbol(wanted, span.start_line, span.end_line) if isinstance(span, BlockSpan) else None
    symbols = file_symbols(text, suffix)
    for match in (
        lambda s: s.name == wanted,
        lambda s: s.name.split(".")[-1] == wanted,
        lambda s: wanted in [part.strip() for part in s.name.split(",")],
    ):
        if hit := next(filter(match, symbols), None):
            return hit
    span = resolve_block_span(text, path, wanted)
    return Symbol(wanted, span.start_line, span.end_line) if isinstance(span, BlockSpan) else None
