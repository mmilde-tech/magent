# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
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


def _brace_span(lines: list[str], open_line: int) -> tuple[int, int] | None:
    """1-based inclusive span from line with opening `{`."""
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
                span = _brace_span(lines, brace_line)
            else:
                for j in range(i + 1, min(i + 8, len(lines))):
                    if "{" in lines[j]:
                        span = _brace_span(lines, j + 1)
                        break
                else:
                    return f"Could not find opening brace for JS function {name!r}"
            if span:
                return BlockSpan(span[0], span[1], "javascript_function", name)
            return f"Unclosed brace for JS function {name!r}"
        m2 = _JS_METHOD.match(line)
        if m2 and m2.group(1) == name and "{" in line:
            span = _brace_span(lines, i + 1)
            if span:
                return BlockSpan(span[0], span[1], "javascript_method", name)
    return f"No JS function {name!r}"


def _resolve_css(text: str, selector: str) -> BlockSpan | str:
    sel = selector.strip().rstrip("{").strip()
    if not sel:
        return "Empty CSS selector"
    lines = text.replace("\r\n", "\n").split("\n")
    norm_sel = " ".join(sel.split())
    for i, line in enumerate(lines):
        stripped = line.strip()
        if "{" in line:
            prelude = line.split("{", 1)[0].strip()
            pre_norm = " ".join(prelude.split())
            if pre_norm == norm_sel or norm_sel in pre_norm or pre_norm.endswith(norm_sel.lstrip(".")):
                span = _rule_line_span(lines, i + 1)
                return BlockSpan(span[0], span[1], "css_rule", sel)
        if stripped.startswith("@"):
            continue
            m = _CSS_SEL.match(line)
            if m and norm_sel in " ".join(m.group(2).split()):
                brace_line = i + 1
                if "{" not in line:
                    for j in range(i + 1, min(i + 4, len(lines))):
                        if "{" in lines[j]:
                            brace_line = j + 1
                            break
                span = _rule_line_span(lines, brace_line)
                return BlockSpan(span[0], span[1], "css_rule", sel)
    return f"No CSS rule for selector {sel!r}"


class _IdFinder(HTMLParser):
    def __init__(self, element_id: str) -> None:
        super().__init__()
        self.element_id = element_id
        self.span: tuple[int, int] | None = None
        self._stack: list[tuple[str, int]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        aid = dict(attrs).get("id")
        line = self.getpos()[0]
        if aid == self.element_id:
            self._stack = [(tag.lower(), line)]
        elif self._stack:
            self._stack.append((tag.lower(), line))

    def handle_endtag(self, tag: str) -> None:
        if not self._stack:
            return
        if tag.lower() == self._stack[0][0]:
            start = self._stack[0][1]
            self.span = (start, self.getpos()[0])
            self._stack = []
        elif self._stack and len(self._stack) > 1:
            self._stack.pop()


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