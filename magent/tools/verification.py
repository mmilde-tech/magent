# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import re
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

import py_compile
import subprocess

from magent.security.workspace_guard import resolve_in_workspace
from magent.tools.validator_capabilities import (
    find_tsconfig,
    get_toolchain_capabilities,
    resolve_esbuild_argv,
    resolve_project_tsc,
)
from magent import config
from magent.tools.web_coherence import expand_web_related_paths, web_coherence_checks

EDIT_TOUCH_TOOLS = frozenset(
    {
        "write_file",
        "edit_file",
        "apply_patch",
        "replace_lines",
        "replace_block",
        "fix_css_duplicate_selectors",
        "inline_scripts",
    }
)

SYNTAX_CHECK_EXTENSIONS = frozenset(
    {
        ".py",
        ".json",
        ".js",
        ".mjs",
        ".cjs",
        ".jsx",
        ".ts",
        ".tsx",
        ".css",
        ".scss",
        ".html",
        ".htm",
        ".toml",
        ".yaml",
        ".yml",
        ".md",
        ".txt",
    }
)

_BALANCE_EXT = frozenset(
    {
        ".py",
        ".js",
        ".mjs",
        ".cjs",
        ".jsx",
        ".ts",
        ".tsx",
        ".css",
        ".scss",
        ".html",
        ".htm",
        ".json",
    }
)

_CSS_PROP = re.compile(r"^[\w-]+\s*:")
_SEPARATOR = re.compile(r"^[=\-]{3,}\s*$")
_SKIP_SEPARATOR_EXT = frozenset({".md", ".markdown", ".yaml", ".yml", ".txt"})
# JS/JSX: trust node --check; delimiter heuristics false-positive on template/CSS in strings.
_SKIP_BALANCE_EXT = frozenset({".py", ".json", ".js", ".mjs", ".cjs", ".jsx"})
_MAX_ISSUES = 12


def _strip_css_comments(text: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end == -1:
                out.append(" ")
                break
            out.append(" " * (end + 2 - i))
            i = end + 2
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


_AT_BLOCK_OPEN = re.compile(r"^\s*@(media|supports|layer)\b", re.IGNORECASE)


def _css_selector_duplicates(text: str, *, max_issues: int = 12) -> list[str]:
    """Same selector twice in the same scope (@media stack) — common after blind edit_file."""
    stripped = _strip_css_comments(text)
    seen: dict[tuple[tuple[str, ...], str], int] = {}
    issues: list[str] = []
    stack: list[str] = []
    depth = 0
    block_start = 0
    line = 1
    in_string: str | None = None
    i = 0
    n = len(stripped)

    def _norm_sel(sel: str) -> str:
        return " ".join(sel.split())

    while i < n:
        ch = stripped[i]
        if in_string:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_string:
                in_string = None
            if ch == "\n":
                line += 1
            i += 1
            continue
        if ch in ("'", '"'):
            in_string = ch
            i += 1
            continue
        if ch == "{":
            prelude = stripped[block_start:i].strip()
            if depth == len(stack):
                if prelude.startswith("@"):
                    if _AT_BLOCK_OPEN.match(prelude):
                        stack.append(_norm_sel(prelude))
                else:
                    sel = _norm_sel(prelude)
                    if sel:
                        key = (tuple(stack), sel)
                        if key in seen:
                            first = seen[key]
                            issues.append(
                                f"Duplicate selector (first at line {first}, again at line {line}): {sel[:100]}"
                            )
                        else:
                            seen[key] = line
                        if len(issues) >= max_issues:
                            return issues
            depth += 1
            block_start = i + 1
        elif ch == "}":
            depth = max(0, depth - 1)
            while len(stack) > depth:
                stack.pop()
            block_start = i + 1
        if ch == "\n":
            line += 1
        i += 1

    return issues


@dataclass
class CssDuplicateRule:
    first_line: int
    dup_line: int
    selector: str


def css_duplicate_rules(text: str, *, max_issues: int = 32) -> list[CssDuplicateRule]:
    """Structured duplicate-selector list (same logic as _css_selector_duplicates)."""
    stripped = _strip_css_comments(text)
    seen: dict[tuple[tuple[str, ...], str], int] = {}
    out: list[CssDuplicateRule] = []
    stack: list[str] = []
    depth = 0
    block_start = 0
    line = 1
    in_string: str | None = None
    i = 0
    n = len(stripped)

    def _norm_sel(sel: str) -> str:
        return " ".join(sel.split())

    while i < n:
        ch = stripped[i]
        if in_string:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_string:
                in_string = None
            if ch == "\n":
                line += 1
            i += 1
            continue
        if ch in ("'", '"'):
            in_string = ch
            i += 1
            continue
        if ch == "{":
            prelude = stripped[block_start:i].strip()
            if depth == len(stack):
                if prelude.startswith("@"):
                    if _AT_BLOCK_OPEN.match(prelude):
                        stack.append(_norm_sel(prelude))
                else:
                    sel = _norm_sel(prelude)
                    if sel:
                        key = (tuple(stack), sel)
                        if key in seen:
                            out.append(
                                CssDuplicateRule(
                                    first_line=seen[key],
                                    dup_line=line,
                                    selector=sel[:200],
                                )
                            )
                        else:
                            seen[key] = line
                        if len(out) >= max_issues:
                            return out
            depth += 1
            block_start = i + 1
        elif ch == "}":
            depth = max(0, depth - 1)
            while len(stack) > depth:
                stack.pop()
            block_start = i + 1
        if ch == "\n":
            line += 1
        i += 1

    return out


def _rule_line_span(lines: list[str], open_brace_line: int) -> tuple[int, int]:
    """1-based inclusive line range for the rule whose `{` is on open_brace_line."""
    start = max(1, open_brace_line)
    while start > 1:
        prev = lines[start - 2].strip()
        if not prev or prev.endswith("}"):
            break
        start -= 1
    depth = 0
    for j in range(start - 1, len(lines)):
        for ch in lines[j]:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return start, j + 1
    return start, len(lines)


def remove_css_duplicate_selectors(text: str, *, max_removals: int = 24) -> tuple[str, int, list[str]]:
    """
    Drop later duplicate rule blocks (same selector + @scope as lint_css reports).
    Returns (new_text, removed_count, notes).
    """
    dups = css_duplicate_rules(text)
    if not dups:
        return text, 0, []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    notes: list[str] = []
    removed = 0
    had_trailing_nl = text.endswith("\n")
    for item in sorted(dups, key=lambda d: d.dup_line, reverse=True):
        if removed >= max_removals:
            break
        start, end = _rule_line_span(lines, item.dup_line)
        if start < 1 or end > len(lines):
            continue
        chunk = "\n".join(lines[start - 1 : end])
        if item.selector[:80] not in chunk.replace("\n", " "):
            continue
        del lines[start - 1 : end]
        while start - 2 >= 0 and not lines[start - 2].strip():
            del lines[start - 2]
            start -= 1
        removed += 1
        notes.append(
            f"Removed duplicate at lines {start}–{end}: {item.selector[:80]}"
        )
    body = "\n".join(lines)
    if had_trailing_nl and not body.endswith("\n"):
        body += "\n"
    return body, removed, notes


def tool_fix_css_duplicate_selectors(
    workspace: Path,
    path: str,
    *,
    backups: object | None = None,
) -> dict:
    """Deterministic removal of duplicate CSS rule blocks (later copy wins delete)."""
    from magent.security.backups import BackupStore
    from magent.tools.filesystem import _atomic_write_text, _detect_newline, _read_text_or_err

    try:
        target = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return {"success": False, "error": str(e)}
    if not target.is_file():
        return {"success": False, "error": f"Not a file: {path}"}
    if target.suffix.lower() not in (".css", ".scss"):
        return {"success": False, "error": "fix_css_duplicate_selectors applies to .css / .scss only."}
    decoded = _read_text_or_err(target)
    if isinstance(decoded, dict):
        return decoded
    text = decoded.text
    before = css_duplicate_rules(text)
    if not before:
        return {
            "success": True,
            "path": path,
            "removed_rules": 0,
            "message": "No duplicate selectors detected.",
        }
    updated, removed, notes = remove_css_duplicate_selectors(text)
    if removed == 0:
        return {
            "success": False,
            "error": "Duplicates reported but none removed — fix manually with edit_file.",
            "path": path,
            "duplicates": [f"line {d.dup_line}: {d.selector[:80]}" for d in before[:12]],
        }
    rel = path.replace("\\", "/")
    if isinstance(backups, BackupStore):
        backups.backup_before_write(target, rel, "fix_css_duplicate_selectors", created=False)
    newline = _detect_newline(text)
    try:
        _atomic_write_text(
            target,
            updated,
            newline=newline,
            encoding=decoded.encoding,
            write_bom=decoded.had_bom,
        )
    except OSError as e:
        return {"success": False, "error": str(e)}
    check = tool_validate_syntax(workspace, path)
    return {
        "success": True,
        "path": path,
        "removed_rules": removed,
        "notes": notes[:16],
        "syntax_check": check,
        "valid": check.get("valid"),
    }


def lint_css(text: str) -> list[str]:
    """Heuristic CSS checks (no external deps). Catches common agent/file corruption."""
    issues: list[str] = []
    brace_depth = 0
    in_string: str | None = None

    for line_no, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith("/*") or stripped.endswith("*/"):
            continue
        visible = raw.strip()
        if _SEPARATOR.match(visible):
            issues.append(
                f"Line {line_no}: markdown-style separator ({visible[:20]}…) is not valid CSS"
            )
            continue

        scan = _strip_css_comments(raw)
        j = 0
        while j < len(scan):
            ch = scan[j]
            if in_string:
                if ch == "\\" and j + 1 < len(scan):
                    j += 2
                    continue
                if ch == in_string:
                    in_string = None
                j += 1
                continue
            if ch in ("'", '"'):
                in_string = ch
                j += 1
                continue
            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth -= 1
                if brace_depth < 0:
                    issues.append(f"Line {line_no}: unexpected '}}'")
                    brace_depth = 0
            j += 1

        body = stripped.rstrip(";").strip()
        if brace_depth == 0 and _CSS_PROP.match(body) and not body.startswith("@"):
            if "{" not in raw and "}" not in raw:
                issues.append(f"Line {line_no}: CSS property outside any rule block: {stripped[:60]}")

        if len(issues) >= _MAX_ISSUES:
            break

    if brace_depth > 0:
        issues.append(f"Unclosed '{{' — missing {brace_depth} closing brace(s)")
    elif brace_depth < 0:
        issues.append("Extra closing '}' in file")

    if len(issues) < _MAX_ISSUES:
        for dup in _css_selector_duplicates(text, max_issues=_MAX_ISSUES - len(issues)):
            issues.append(dup)
            if len(issues) >= _MAX_ISSUES:
                break

    return issues


class _HtmlStructureParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.errors: list[str] = []

    def error(self, message: str) -> None:
        self.errors.append(message)


_HTML_VOID = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_HTML_OPEN = re.compile(r"<([a-zA-Z][\w-]*)\b([^>]*)/?>", re.S)
_HTML_CLOSE = re.compile(r"</([a-zA-Z][\w-]*)\s*>", re.S)
# e.g. </div class="card-container"> — not HTML; stdlib parser and _HTML_CLOSE both miss it.
_HTML_MALFORMED_CLOSE = re.compile(r"</([a-zA-Z][\w-]*)(\s+[^>]+)>", re.I)


def _lint_malformed_html_closes(text: str) -> list[str]:
    issues: list[str] = []
    for line_no, raw in enumerate(text.splitlines(), 1):
        for m in _HTML_MALFORMED_CLOSE.finditer(raw):
            name = m.group(1)
            issues.append(
                f"Line {line_no}: invalid closing tag </{name}{m.group(2)}> "
                f"(use </{name}> with no attributes)"
            )
            if len(issues) >= _MAX_ISSUES:
                return issues
    return issues


def _lint_html_tag_stack(text: str) -> list[str]:
    """Match open/close tags; stdlib HTMLParser auto-repairs invalid trees and misses this."""
    issues: list[str] = []
    stack: list[tuple[str, int]] = []
    for line_no, raw in enumerate(text.splitlines(), 1):
        line = re.sub(r"<!--.*?-->", "", raw)
        line = _HTML_MALFORMED_CLOSE.sub(r"</\1>", line)
        if "<!" in line and "DOCTYPE" in line.upper():
            continue
        events: list[tuple[int, str, str]] = []
        for m in _HTML_CLOSE.finditer(line):
            events.append((m.start(), "close", m.group(1).lower()))
        for m in _HTML_OPEN.finditer(line):
            name = m.group(1).lower()
            attrs = (m.group(2) or "").strip()
            tag_raw = m.group(0)
            if name in _HTML_VOID:
                continue
            if attrs.endswith("/") or tag_raw.rstrip().endswith("/>"):
                continue
            events.append((m.start(), "open", name))
        events.sort(key=lambda item: item[0])
        for _, kind, name in events:
            if kind == "close":
                if not stack:
                    issues.append(f"Line {line_no}: extra </{name}> with no matching open tag")
                    continue
                open_name, open_line = stack.pop()
                if open_name != name:
                    issues.append(
                        f"Line {line_no}: </{name}> does not match <{open_name}> opened on line {open_line}"
                    )
            else:
                stack.append((name, line_no))
        if len(issues) >= _MAX_ISSUES:
            break
    for open_name, open_line in reversed(stack):
        issues.append(f"Line {open_line}: unclosed <{open_name}>")
        if len(issues) >= _MAX_ISSUES:
            break
    return issues[:_MAX_ISSUES]


def lint_universal(text: str, ext: str) -> list[str]:
    """Phase B: corruption checks on any checked text file."""
    issues: list[str] = []
    if "\x00" in text:
        issues.append("File contains NUL bytes (binary/corruption)")
    if ext not in _SKIP_SEPARATOR_EXT:
        for line_no, raw in enumerate(text.splitlines(), 1):
            stripped = raw.strip()
            if _SEPARATOR.match(stripped):
                issues.append(
                    f"Line {line_no}: markdown-style separator ({stripped[:24]}…) is not valid source"
                )
            if len(issues) >= _MAX_ISSUES:
                return issues
    if ext in _BALANCE_EXT and ext not in _SKIP_BALANCE_EXT:
        issues.extend(_lint_delimiter_balance(text, ext))
    return issues[:_MAX_ISSUES]


def _strip_strings_and_comments_for_balance(text: str, ext: str) -> str:
    """Rough strip for delimiter balance (not full lexing)."""
    if ext in (".html", ".htm"):
        text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    elif ext in (".css", ".scss"):
        text = _strip_css_comments(text)
    else:
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        text = re.sub(r"(^|[^:])//.*", r"\1", text, flags=re.M)
        if ext == ".py":
            text = re.sub(r"#.*", "", text)
        if ext == ".json":
            text = re.sub(r'"([^"\\]|\\.)*"', '""', text)
    text = re.sub(r"'([^'\\]|\\.)*'", "''", text)
    text = re.sub(r'"([^"\\]|\\.)*"', '""', text)
    return text


def _lint_delimiter_balance(text: str, ext: str) -> list[str]:
    scrubbed = _strip_strings_and_comments_for_balance(text, ext)
    pairs = [("{", "}"), ("(", ")"), ("[", "]")]
    issues: list[str] = []
    for open_ch, close_ch in pairs:
        depth = 0
        line = 1
        for i, ch in enumerate(scrubbed):
            if ch == "\n":
                line += 1
            if ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth < 0:
                    issues.append(
                        f"Unexpected '{close_ch}' without matching '{open_ch}' (near line {line})"
                    )
                    depth = 0
                    break
        if depth > 0:
            issues.append(f"Unclosed '{open_ch}' — missing {depth} '{close_ch}'")
    return issues[:4]


def lint_html(text: str) -> list[str]:
    issues: list[str] = []
    issues.extend(_lint_malformed_html_closes(text))
    issues.extend(_lint_html_tag_stack(text))
    for line_no, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        if _SEPARATOR.match(stripped):
            issues.append(f"Line {line_no}: invalid separator line in HTML")
        if len(issues) >= _MAX_ISSUES:
            return issues
    parser = _HtmlStructureParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception as exc:
        issues.append(f"HTML parse error: {exc}")
    issues.extend(parser.errors[: max(0, _MAX_ISSUES - len(issues))])
    return issues


def _validation_ok(path: str, language: str, *, method: str = "") -> dict:
    out: dict = {"success": True, "path": path, "language": language, "valid": True}
    if method:
        out["method"] = method
    return out


def _validation_fail(
    path: str,
    language: str,
    issues: list[str] | str,
    *,
    method: str = "",
) -> dict:
    if isinstance(issues, str):
        err_list = [issues]
        err_str = issues
    else:
        err_list = issues
        err_str = "; ".join(issues[:5])
    out: dict = {
        "success": True,
        "path": path,
        "language": language,
        "valid": False,
        "errors": err_list,
        "error": err_str[:2000],
    }
    if method:
        out["method"] = method
    return out


def _validation_unknown(path: str, note: str) -> dict:
    caps = get_toolchain_capabilities()
    return {
        "success": True,
        "path": path,
        "valid": None,
        "note": note,
        "toolchain": caps.summary_lines(),
    }


def _run_cmd(argv: list[str], *, cwd: Path | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
    kw: dict = {
        "capture_output": True,
        "text": True,
        "timeout": timeout,
        "cwd": str(cwd) if cwd else None,
    }
    if sys.platform == "win32":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(argv, **kw)


def _validate_python(target: Path, path: str) -> dict:
    try:
        py_compile.compile(str(target), doraise=True)
        return _validation_ok(path, "python", method="py_compile")
    except py_compile.PyCompileError as e:
        return _validation_fail(path, "python", str(e), method="py_compile")


def _validate_json(target: Path, path: str, text: str) -> dict:
    try:
        json.loads(text)
        return _validation_ok(path, "json", method="json.loads")
    except json.JSONDecodeError as e:
        return _validation_fail(path, "json", str(e), method="json.loads")


def _validate_javascript(target: Path, path: str) -> dict:
    caps = get_toolchain_capabilities()
    if not caps.node:
        return _validation_unknown(path, "Node.js not on PATH (needed for .js validation).")
    completed = _run_cmd([caps.node, "--check", str(target)])
    if completed.returncode != 0:
        err = (completed.stderr or completed.stdout or "syntax error").strip()
        low = err.lower()
        if "cannot use import statement" in low or "unexpected token 'export'" in low:
            return _validation_unknown(
                path,
                "ES module syntax — node --check needs package.json type:module or use .mjs.",
            )
        return _validation_fail(path, "javascript", err, method="node --check")
    return _validation_ok(path, "javascript", method="node --check")


def _validate_jsx_ts(workspace: Path, target: Path, path: str, *, loader: str) -> dict:
    argv = resolve_esbuild_argv()
    if not argv:
        return _validation_unknown(
            path,
            f"No esbuild for .{loader} (install Node.js; npm i -D esbuild or typescript).",
        )
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".bundle.js", delete=False, encoding="utf-8"
    ) as tmp:
        outfile = tmp.name
    try:
        suffix = target.suffix.lower()
        completed = _run_cmd(
            [
                *argv,
                str(target),
                f"--loader:{suffix}={loader}",
                f"--outfile={outfile}",
            ],
            cwd=workspace,
        )
        if completed.returncode != 0:
            err = (completed.stderr or completed.stdout or "esbuild failed").strip()
            return _validation_fail(path, loader, err[:2000], method="esbuild")
        return _validation_ok(path, loader, method="esbuild")
    finally:
        try:
            Path(outfile).unlink(missing_ok=True)
        except OSError:
            pass


def _validate_typescript(workspace: Path, target: Path, path: str) -> dict:
    tsc_argv = resolve_project_tsc(workspace)
    tsconfig = find_tsconfig(workspace, target)
    if tsc_argv and tsconfig:
        completed = _run_cmd(
            [*tsc_argv, "--noEmit", "-p", str(tsconfig)],
            cwd=tsconfig.parent,
            timeout=180,
        )
        if completed.returncode != 0:
            raw = (completed.stderr or completed.stdout or "").strip()
            rel = path.replace("\\", "/")
            lines = [ln for ln in raw.splitlines() if rel in ln.replace("\\", "/") or "(" in ln]
            snippet = "\n".join(lines[:8]) if lines else raw[:2000]
            return _validation_fail(path, "typescript", snippet or raw, method="tsc --noEmit (project)")
        return _validation_ok(path, "typescript", method="tsc --noEmit (project)")

    if tsc_argv:
        completed = _run_cmd(
            [
                *tsc_argv,
                "--noEmit",
                "--skipLibCheck",
                "--jsx",
                "react-jsx",
                "--moduleResolution",
                "bundler",
                "--module",
                "esnext",
                "--target",
                "ES2020",
                "--isolatedModules",
                str(target),
            ],
            cwd=workspace,
        )
        if completed.returncode == 0:
            return _validation_ok(path, "typescript", method="tsc --noEmit (file)")
        err = (completed.stderr or completed.stdout or "").strip()[:2000]
        return _validation_fail(path, "typescript", err, method="tsc --noEmit (file)")

    loader = "tsx" if target.suffix.lower() == ".tsx" else "ts"
    loose = _validate_jsx_ts(workspace, target, path, loader=loader)
    if loose.get("valid") is not None:
        return loose
    return _validation_unknown(
        path,
        "Install Node.js and TypeScript (npm i -D typescript) for .ts/.tsx checks.",
    )


def _validate_css(path: str, text: str) -> dict:
    issues = lint_css(text)
    if issues:
        return _validation_fail(path, "css", issues, method="css-heuristic")
    return _validation_ok(path, "css", method="css-heuristic")


def html_structure_issues(rel_path: str, text: str) -> list[str]:
    """Human-readable HTML structure problems (shared by syntax gate and web smoke)."""
    return [f"{rel_path}: {item}" for item in lint_html(text)]


_SCRIPT_SRC = re.compile(
    r"""<script\b[^>]*\bsrc\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)


def _audit_html_script_refs(workspace: Path, rel_path: str, text: str) -> list[str]:
    """Broken script hrefs (#theme-toggle often in a separate file)."""
    ws = workspace.resolve()
    out: list[str] = []
    for m in _SCRIPT_SRC.finditer(text):
        raw = m.group(1).strip().split("?")[0].split("#")[0]
        if not raw or raw.startswith(("http://", "https://", "//", "data:")):
            continue
        rel = raw.replace("\\", "/").lstrip("./")
        if ".." in rel:
            continue
        if not (ws / rel).is_file():
            out.append(
                f"{rel_path}: <script src=\"{raw}\"> missing on disk "
                f"(page JS will not run — fix script path or create the file)"
            )
    return out


def audit_html_sources(workspace: Path, rel_paths: list[str]) -> list[str]:
    """Lint HTML files on disk before headless smoke (catches breaks Playwright will not)."""
    failures: list[str] = []
    seen: set[str] = set()
    for rel in rel_paths:
        norm = rel.replace("\\", "/")
        if norm in seen:
            continue
        seen.add(norm)
        if Path(norm).suffix.lower() not in (".html", ".htm"):
            continue
        try:
            target = resolve_in_workspace(workspace, norm)
            text = target.read_text(encoding="utf-8", errors="replace")
        except PermissionError:
            failures.append(f"{norm}: path outside workspace")
            continue
        except OSError as exc:
            failures.append(f"{norm}: cannot read ({exc!s})"[:200])
            continue
        failures.extend(_audit_html_script_refs(workspace, norm, text))
        issues = lint_html(text)
        if issues:
            failures.extend(html_structure_issues(norm, text))
            if len(failures) >= _MAX_ISSUES:
                return failures[:_MAX_ISSUES]
    return failures


def _validate_html(path: str, text: str) -> dict:
    issues = lint_html(text)
    if issues:
        structural = (
            "extra </" in i
            or "unclosed <" in i
            or "does not match" in i
            or "invalid closing tag" in i
            for i in issues
        )
        method = "html-structure" if any(structural) else "html-heuristic"
        return _validation_fail(path, "html", issues, method=method)
    return _validation_ok(path, "html", method="html-structure")


def _validate_toml(target: Path, path: str, text: str) -> dict:
    try:
        tomllib.loads(text)
        return _validation_ok(path, "toml", method="tomllib")
    except tomllib.TOMLDecodeError as e:
        return _validation_fail(path, "toml", str(e), method="tomllib")


def _validate_yaml(path: str, text: str) -> dict:
    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError:
        return _validation_unknown(path, "PyYAML not installed (pip install pyyaml) for .yaml syntax.")
    try:
        yaml.safe_load(text)
        return _validation_ok(path, "yaml", method="pyyaml")
    except yaml.YAMLError as e:
        return _validation_fail(path, "yaml", str(e), method="pyyaml")


def _validate_universal_only(path: str, ext: str) -> dict:
    return _validation_ok(path, ext.lstrip(".") or "text", method="universal-lint-only")


EXT_VALIDATORS: dict[str, object] = {}


def _register_validators() -> None:
    EXT_VALIDATORS.update(
        {
            ".py": lambda ws, t, p, tx: _validate_python(t, p),
            ".json": lambda ws, t, p, tx: _validate_json(t, p, tx),
            ".js": lambda ws, t, p, tx: _validate_javascript(t, p),
            ".mjs": lambda ws, t, p, tx: _validate_javascript(t, p),
            ".cjs": lambda ws, t, p, tx: _validate_javascript(t, p),
            ".jsx": lambda ws, t, p, tx: _validate_jsx_ts(ws, t, p, loader="jsx"),
            ".ts": lambda ws, t, p, tx: _validate_typescript(ws, t, p),
            ".tsx": lambda ws, t, p, tx: _validate_typescript(ws, t, p),
            ".css": lambda ws, t, p, tx: _validate_css(p, tx),
            ".scss": lambda ws, t, p, tx: _validate_css(p, tx),
            ".html": lambda ws, t, p, tx: _validate_html(p, tx),
            ".htm": lambda ws, t, p, tx: _validate_html(p, tx),
            ".toml": lambda ws, t, p, tx: _validate_toml(t, p, tx),
            ".yaml": lambda ws, t, p, tx: _validate_yaml(p, tx),
            ".yml": lambda ws, t, p, tx: _validate_yaml(p, tx),
            ".md": lambda ws, t, p, tx: _validate_universal_only(p, ".md"),
            ".txt": lambda ws, t, p, tx: _validate_universal_only(p, ".txt"),
        }
    )


_register_validators()


def tool_verify_file(workspace: Path, path: str) -> dict:
    try:
        target = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return {"success": False, "error": str(e)}
    exists = target.exists()
    is_file = target.is_file()
    size = target.stat().st_size if exists and is_file else 0
    return {
        "success": True,
        "path": path,
        "exists": exists,
        "is_file": is_file,
        "size_bytes": size,
    }


def tool_validate_syntax(workspace: Path, path: str) -> dict:
    try:
        target = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return {"success": False, "error": str(e)}
    if not target.is_file():
        return {"success": False, "error": f"Not a file: {path}"}

    ext = target.suffix.lower()
    if ext not in SYNTAX_CHECK_EXTENSIONS:
        return _validation_unknown(path, f"No built-in validator for {ext}; use run_terminal if needed.")

    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return {"success": False, "error": str(e)}

    _JS_NODE_FIRST = frozenset({".js", ".mjs", ".cjs"})
    validator = EXT_VALIDATORS.get(ext)
    if ext in _JS_NODE_FIRST and validator:
        try:
            node_result = validator(workspace, target, path, text)  # type: ignore[operator]
        except (subprocess.TimeoutExpired, OSError) as e:
            return {"success": False, "error": str(e)}
        if node_result.get("valid") is not True:
            return node_result
        universal = lint_universal(text, ext)
        if universal:
            return _validation_fail(path, "universal", universal, method="universal-lint")
        return node_result

    universal = lint_universal(text, ext)
    if universal:
        return _validation_fail(path, "universal", universal, method="universal-lint")

    if not validator:
        return _validation_unknown(path, f"No validator registered for {ext}")

    try:
        return validator(workspace, target, path, text)  # type: ignore[operator]
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "Validation timed out."}
    except OSError as e:
        return {"success": False, "error": str(e)}


def toolchain_status_lines() -> list[str]:
    return get_toolchain_capabilities().summary_lines()


def syntax_check_path(workspace: Path, path: str) -> dict:
    """Run validate_syntax for gate/summary (same as tool)."""
    return tool_validate_syntax(workspace, path)


def gate_failure_label(item: dict) -> str:
    """Short category for activity log (syntax gate / UI)."""
    if item.get("kind") == "missing_file":
        return "MISSING FILE"
    if item.get("language") == "eslint":
        return "ESLINT"
    if item.get("language") == "web":
        return "WEB"
    path = str(item.get("path") or "")
    if path.startswith("web "):
        return "WEB"
    return "SYNTAX"


@dataclass
class SyntaxGateReport:
    touched: list[str]
    failures: list[dict]
    unknowns: list[dict]
    passed: bool

    def activity_lines(self) -> list[str]:
        lines: list[str] = []
        if not self.touched:
            return lines
        lines.append(f"Syntax gate — {len(self.touched)} edited file(s) checked")
        for item in self.failures:
            err = item.get("error") or item.get("errors")
            if isinstance(err, list):
                err = "; ".join(err[:2])
            label = gate_failure_label(item)
            path = item.get("path") or "?"
            lines.append(f"FAIL [{label}] {path}: {str(err)[:120]}")
        for item in self.unknowns:
            lines.append(f"UNKNOWN {item.get('path')}: no built-in checker ({item.get('note', '')[:80]})")
        if self.passed and not self.failures:
            if self.unknowns:
                lines.append("Gate: passed (with unchecked file types — see UNKNOWN)")
            else:
                lines.append("Gate: all edited files passed syntax checks")
        return lines


def evaluate_syntax_gate(
    workspace: Path,
    paths: set[str] | list[str],
    *,
    strict_unknown: bool,
) -> SyntaxGateReport:
    touched = {p.replace("\\", "/") for p in paths}
    ordered = sorted(touched | expand_web_related_paths(workspace, list(paths)))
    failures: list[dict] = []
    unknowns: list[dict] = []
    for path in ordered:
        check = syntax_check_path(workspace, path)
        if not check.get("success"):
            err = str(check.get("error", "validation failed"))
            item: dict = {"path": path, "error": err}
            if err.startswith("Not a file:"):
                rel = path
                if ": " in err:
                    rel = err.split(": ", 1)[1].strip() or rel
                item["kind"] = "missing_file"
                item["error"] = (
                    f"Missing on disk: {rel}. Create it with write_file only "
                    "(parent folders are created automatically). "
                    "Do not rewrite index.html or other files that already passed."
                )
            failures.append(item)
            continue
        valid = check.get("valid")
        if valid is False:
            failures.append(
                {
                    "path": path,
                    "language": check.get("language"),
                    "error": check.get("error"),
                    "errors": check.get("errors"),
                }
            )
        elif valid is None:
            unknowns.append(
                {"path": path, "note": check.get("note", "no validator"), "check": check}
            )
    failures.extend(web_coherence_checks(workspace, ordered))
    if config.ESLINT_GATE_ENABLED:
        from magent.tools.project_diagnostics import eslint_failures_for_touched

        failures.extend(eslint_failures_for_touched(workspace, paths))
    passed = not failures and (not strict_unknown or not unknowns)
    return SyntaxGateReport(touched=ordered, failures=failures, unknowns=unknowns, passed=passed)


def _failures_are_missing_files_only(failures: list[dict]) -> bool:
    if not failures:
        return False
    return all(item.get("kind") == "missing_file" for item in failures)


def syntax_gate_nudge_message(report: SyntaxGateReport) -> str:
    parts = [
        "Syntax verification blocked finishing this turn. Resolve every item below, then edit and validate_syntax.",
    ]
    from magent.core.syntax_remediation import syntax_gate_remediation_lines

    for line in syntax_gate_remediation_lines(report.failures):
        parts.append(line)
    if any(f.get("language") == "eslint" for f in report.failures):
        parts.append(
            "ESLint reported issues on touched JS/TS files — fix lint errors "
            "(or adjust eslint config in the project)."
        )
    if _failures_are_missing_files_only(report.failures):
        parts.append(
            "Surgical fix: call write_file ONLY for each missing path below — "
            "scope CSS/JS to classes and sections already present in HTML. "
            "Do not regenerate the whole project or unrelated files."
        )
    else:
        parts.append(
            "On gate retry, change only what failed — do not rewrite unrelated files that already passed. "
            "Web FAIL items often need coordinated HTML + CSS + JS fixes (not chat-only summaries)."
        )
    parts.append("")
    for item in report.failures:
        path = item.get("path", "?")
        err = item.get("error") or item.get("errors")
        if isinstance(err, list):
            err = "\n".join(f"  - {e}" for e in err)
        parts.append(f"• FAIL {path}\n{err}")
    for item in report.unknowns:
        if report.failures:
            continue
        path = item.get("path", "?")
        note = item.get("note", "no built-in checker")
        parts.append(
            f"• UNKNOWN {path}: {note}. Run validate_syntax, or in FULL mode run the project's "
            f"TypeScript/build linter, then confirm valid syntax before finishing."
        )
    if report.unknowns and report.failures:
        parts.append("")
        parts.append("(UNKNOWN = no built-in checker yet; fix FAIL items first.)")
    return "\n".join(parts)
