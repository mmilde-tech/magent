# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Resolve symbol/CSS/HTML block line spans for read_block / replace_block."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from tools.verification import _rule_line_span

_JS_FUNC = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(",
)
_JS_METHOD = re.compile(
    r"^\s*(?:async\s+)?(\w+)\s*\([^)]*\)\s*\{",
)
_JS_ARROW = re.compile(
    r"^\s*(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>",
)
_CSS_SEL = re.compile(r"^(\s*)([.#][\w-]+(?:[^{]*)?)\s*\{?\s*$")


@dataclass(frozen=True)
class BlockSpan:
    start_line: int
    end_line: int
    kind: str
    selector: str


def _normalize_selector(selector: str) -> str:
    s = (selector or "").strip()
    if s.startswith("#") and len(s) > 1:
        return s[1:]
    return s


def _brace_span_js_aware(lines: list[str], open_line: int) -> tuple[int, int] | None:
    """Brace balance from open_line, ignoring `{`/`}` inside strings and comments."""
    start = max(1, open_line)
    depth = 0
    started = False
    in_str: str | None = None
    escape = False
    in_line_comment = False
    in_block_comment = False

    for i in range(start - 1, len(lines)):
        line = lines[i]
        col = 0
        while col < len(line):
            ch = line[col]
            nxt = line[col + 1] if col + 1 < len(line) else ""
            if in_line_comment:
                break
            if in_block_comment:
                if ch == "*" and nxt == "/":
                    in_block_comment = False
                    col += 2
                    continue
                col += 1
                continue
            if in_str:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == in_str:
                    in_str = None
                col += 1
                continue
            if ch == "/" and nxt == "/":
                in_line_comment = True
                col += 2
                continue
            if ch == "/" and nxt == "*":
                in_block_comment = True
                col += 2
                continue
            if ch in ("'", '"', "`"):
                in_str = ch
                col += 1
                continue
            if ch == "{":
                depth += 1
                started = True
            elif ch == "}":
                depth -= 1
                if started and depth == 0:
                    return start, i + 1
            col += 1
        in_line_comment = False
    return None


def _brace_span(lines: list[str], open_line: int) -> tuple[int, int] | None:
    """Fallback naive span (CSS)."""
    start = max(1, open_line)
    depth = 0
    started = False
    for i in range(start - 1, len(lines)):
        for ch in lines[i]:
            if ch == "{":
                depth += 1
                started = True
            elif ch == "}":
                depth -= 1
                if started and depth == 0:
                    return start, i + 1
    return None


def _resolve_python(text: str, selector: str) -> BlockSpan | str:
    sel = selector.strip()
    class_name: str | None = None
    func_name = sel
    if "." in sel:
        class_name, func_name = sel.split(".", 1)
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return f"Python parse error: {e}"
    for node in tree.body:
        if class_name:
            if isinstance(node, ast.ClassDef) and node.name == class_name:
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == func_name:
                        end = item.end_lineno or item.lineno
                        return BlockSpan(item.lineno, end, "python_method", f"{class_name}.{func_name}")
                return f"No method {func_name!r} on class {class_name!r}"
        else:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
                end = node.end_lineno or node.lineno
                return BlockSpan(node.lineno, end, "python_function", func_name)
            if isinstance(node, ast.ClassDef) and node.name == func_name:
                end = node.end_lineno or node.lineno
                return BlockSpan(node.lineno, end, "python_class", func_name)
    return f"No Python def/class {sel!r}"


def _resolve_js(text: str, selector: str) -> BlockSpan | str:
    name = selector.strip()
    lines = text.replace("\r\n", "\n").split("\n")
    for i, line in enumerate(lines):
        m = _JS_FUNC.match(line) or _JS_ARROW.match(line)
        if m and m.group(1) == name:
            brace_line = i + 1
            if "{" in line:
                span = _brace_span_js_aware(lines, brace_line)
            else:
                span = None
                for j in range(i + 1, min(i + 8, len(lines))):
                    if "{" in lines[j]:
                        span = _brace_span_js_aware(lines, j + 1)
                        break
                if span is None:
                    return f"Could not find opening brace for JS function {name!r}"
            if span:
                return BlockSpan(span[0], span[1], "javascript_function", name)
            return f"Unclosed brace for JS function {name!r}"
        m2 = _JS_METHOD.match(line)
        if m2 and m2.group(1) == name and "{" in line:
            span = _brace_span_js_aware(lines, i + 1)
            if span:
                return BlockSpan(span[0], span[1], "javascript_method", name)
    return f"No JS function {name!r}"


def _css_rule_matches(query: str, prelude: str) -> bool:
    q = " ".join(query.split())
    p = " ".join(prelude.split())
    if q == p:
        return True
    if q.startswith("."):
        token = q[1:]
        if not token or " " in q:
            return False
        if re.search(rf"(^|[\s>+~,.(])\.{re.escape(token)}([\s{{:,.#]|$)", p):
            if p == q or p.endswith(q) or f" {q}" in f" {p} ":
                return True
        return False
    if q.startswith("#"):
        return p == q or p.endswith(q)
    return False


def _resolve_css(text: str, selector: str) -> BlockSpan | str:
    sel = selector.strip().rstrip("{").strip()
    if not sel:
        return "Empty CSS selector"
    lines = text.replace("\r\n", "\n").split("\n")
    matches: list[tuple[int, int, str]] = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("@"):
            continue
        prelude = ""
        brace_line = i + 1
        if "{" in line:
            prelude = line.split("{", 1)[0].strip()
        else:
            m = _CSS_SEL.match(line)
            if m:
                prelude = m.group(2).strip()
                for j in range(i + 1, min(i + 4, len(lines))):
                    if "{" in lines[j]:
                        brace_line = j + 1
                        break
        if not prelude:
            continue
        if not _css_rule_matches(sel, prelude):
            continue
        span = _rule_line_span(lines, brace_line)
        matches.append((span[0], span[1], prelude))
    if not matches:
        return f"No CSS rule for selector {sel!r}"
    if len(matches) > 1:
        preludes = ", ".join(m[2][:40] for m in matches[:4])
        return (
            f"Ambiguous CSS selector {sel!r} — {len(matches)} rules "
            f"({preludes}). Use read_file with line_numbers or a longer selector."
        )
    s0, s1, prelude = matches[0]
    return BlockSpan(s0, s1, "css_rule", sel)


class _IdFinder(HTMLParser):
    def __init__(self, element_id: str) -> None:
        super().__init__()
        self.element_id = element_id
        self.span: tuple[int, int] | None = None
        self._active = False
        self._depth = 0
        self._start_line = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        aid = dict(attrs).get("id")
        line = self.getpos()[0]
        if aid == self.element_id and not self._active:
            self._active = True
            self._depth = 1
            self._start_line = line
            return
        if self._active:
            self._depth += 1

    def handle_endtag(self, tag: str) -> None:
        if not self._active:
            return
        self._depth -= 1
        if self._depth <= 0:
            self.span = (self._start_line, self.getpos()[0])
            self._active = False
            self._depth = 0


def _resolve_html_id(text: str, selector: str) -> BlockSpan | str:
    eid = _normalize_selector(selector)
    if not eid:
        return "Empty HTML id selector"
    pat = re.compile(
        rf"""\bid\s*=\s*["']{re.escape(eid)}["']""",
        re.I,
    )
    if not pat.search(text):
        return f"No HTML element with id={eid!r}"
    parser = _IdFinder(eid)
    try:
        parser.feed(text)
        parser.close()
    except Exception as e:
        return f"HTML parse error: {e}"
    if parser.span:
        return BlockSpan(parser.span[0], parser.span[1], "html_element", f"#{eid}")
    lines = text.replace("\r\n", "\n").split("\n")
    for i, line in enumerate(lines):
        if pat.search(line):
            return BlockSpan(i + 1, min(i + 3, len(lines)), "html_element", f"#{eid}")
    return f"Could not bound element id={eid!r}"


def resolve_block_span(text: str, path: str, selector: str) -> BlockSpan | str:
    ext = Path(path).suffix.lower()
    if ext == ".py":
        return _resolve_python(text, selector)
    if ext in (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"):
        return _resolve_js(text, selector)
    if ext in (".css", ".scss"):
        return _resolve_css(text, selector)
    if ext in (".html", ".htm"):
        return _resolve_html_id(text, selector)
    return f"No block resolver for {ext} — use read_file + replace_lines"