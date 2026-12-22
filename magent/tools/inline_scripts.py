# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Make an HTML page work when opened by double-click (file://).

Browsers refuse local ES modules on file:// pages. Inlining them is mechanical, so it is done
here on disk: a local model would spend many minutes retyping code that already exists.
Anything this small bundler cannot carry over faithfully is refused, never guessed.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from magent.config import PermissionMode
from magent.security.backups import BackupStore
from magent.security.permissions import can_write
from magent.security.protected_paths import protected_path_reason_resolved
from magent.security.workspace_guard import resolve_in_workspace
from magent.tools.text_encoding import TextReadFailure, read_workspace_text_file

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)
_ATTR = r"""\b{name}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))"""
_REMOTE = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.I)
_IMPORT = re.compile(
    r"(?:^|(?<=;))[ \t]*import\b\s*(?:(?P<clause>[^\"'`;()]*?)\s*\bfrom\b\s*)?(?P<q>[\"'])", re.M
)
_EXPORT_DECL = re.compile(
    r"^([ \t]*)export\s+((?:const|let|var|class|async\s+function|function)\b\s*\*?\s*)([\w$]+)", re.M
)
_EXPORT_LIST = re.compile(r"^[ \t]*export\s*\{([^}]*)\}[ \t]*(from\b)?;?", re.M)
_EXPORT_DEFAULT = re.compile(r"^([ \t]*)export\s+default\b", re.M)
_LOCAL_LOAD = re.compile(r"""(?:\bfetch|\.load|\.loadAsync)\(\s*["'`](?!https?:|data:|blob:|//)([^"'`]+)""")
_REGEX_BEFORE = set("(,=:[!&|?{};+-*%~^<>\n")


class InlineError(ValueError):
    """The page uses something that cannot be inlined safely."""


def _attr(attrs: str, name: str) -> str | None:
    m = re.search(_ATTR.format(name=name), attrs, re.I)
    return next((g for g in m.groups() if g is not None), "") if m else None


def mask_js(src: str) -> str:
    """Same-length copy with comments, strings, templates, and regexes blanked (quotes stay)."""
    out = list(src)
    i, n, prev = 0, len(src), "\n"

    def blank(a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    def template_end(k: int) -> int:
        while k < n and src[k] != "`":
            if src[k] == "\\":
                k += 2
            elif src.startswith("${", k):
                depth, k = 1, k + 2
                while k < n and depth:
                    if src[k] == "`":
                        k = template_end(k + 1)
                    elif src[k] in "\"'":
                        k = string_end(k)
                    else:
                        depth += {"{": 1, "}": -1}.get(src[k], 0)
                        k += 1
            else:
                k += 1
        return k + 1

    def string_end(k: int) -> int:
        quote, k = src[k], k + 1
        while k < n and src[k] not in (quote, "\n"):
            k += 2 if src[k] == "\\" else 1
        return k + 1

    while i < n:
        c = src[i]
        if src.startswith("//", i) or src.startswith("/*", i):
            end = src.find("\n" if src[i + 1] == "/" else "*/", i + 2)
            end = n if end < 0 else end + (0 if src[i + 1] == "/" else 2)
            blank(i, end)
            i = end
            continue
        end = 0
        if c in "\"'":
            end = string_end(i)
        elif c == "`":
            end = template_end(i + 1)
        elif c == "/" and (
            prev in _REGEX_BEFORE
            or re.search(r"\b(?:return|typeof|case|in|of)\s*$", src[max(0, i - 12) : i])
        ):
            m = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/").match(src, i)
            end = m.end() if m else 0
        if end:
            blank(i + 1, end - 1)
            prev, i = '"', end
            continue
        if not c.isspace():
            prev = c
        i += 1
    return "".join(out)


def _split_names(text: str) -> list[tuple[str, str]]:
    """``a, b as c`` → [(a, a), (b, c)]"""
    pairs = []
    for part in text.split(","):
        words = part.split()
        if len(words) == 1:
            pairs.append((words[0], words[0]))
        elif len(words) == 3 and words[1] == "as":
            pairs.append((words[0], words[2]))
        elif words:
            raise InlineError(f"unsupported import/export list: {part.strip()}")
    return pairs


@dataclass
class _Bundle:
    workspace: Path
    importmap: dict[str, str]
    page_dir: Path
    external: dict[str, None] = field(default_factory=dict)
    parts: list[str] = field(default_factory=list)
    names: dict[Path, tuple[str, set[str]]] = field(default_factory=dict)
    active: list[Path] = field(default_factory=list)

    def resolve(self, spec: str, base: Path) -> Path | None:
        """Local file for an import specifier, or None for a remote / package import."""
        if spec in self.importmap:
            spec, base = self.importmap[spec], self.page_dir
        elif not spec.startswith((".", "/")):
            return None
        if _REMOTE.match(spec):
            return None
        clean = re.split(r"[?#]", spec)[0]
        target = self.workspace / clean.lstrip("/") if clean.startswith("/") else base / clean
        target = target.resolve()
        if not target.is_relative_to(self.workspace.resolve()) or not target.is_file():
            raise InlineError(f"imported file not found in the workspace: {spec}")
        return target

    def add_module(self, path: Path) -> tuple[str, set[str]]:
        if path in self.names:
            return self.names[path]
        if path in self.active:
            raise InlineError(f"circular import through {path.name}")
        self.active.append(path)
        code, exports = self.transform(_read(path), path.parent, path.name)
        self.active.pop()
        var = f"__module_{len(self.names) + 1}"
        returned = ", ".join(f"{json.dumps(k)}: {v}" for k, v in exports.items())
        self.parts.append(
            f"// --- {path.name} ---\nconst {var} = (() => {{\n{code}\nreturn {{ {returned} }};\n}})();"
        )
        self.names[path] = (var, set(exports))
        return self.names[path]

    def transform(self, src: str, base: Path, label: str) -> tuple[str, dict[str, str]]:
        """Rewrite imports and exports; returns code and exported name → local name."""
        masked = mask_js(src)
        if re.search(r"\bimport\.meta\b", masked):
            raise InlineError(f"{label} uses import.meta")
        for m in re.finditer(r"\bimport\s*\(\s*([\"'])", masked):
            end = masked.index(m.group(1), m.end())
            if self.resolve(src[m.end() : end], base):
                raise InlineError(f"{label} uses a dynamic import() of a local file")
        edits: list[tuple[int, int, str]] = []
        for m in _IMPORT.finditer(masked):
            close = masked.index(m.group("q"), m.end())
            end = close + 1
            tail = re.compile(r"[ \t]*;?").match(masked, end)
            end = tail.end() if tail else end
            if re.match(r"\s*(?:with|assert)\s*\{", masked[end:]):
                raise InlineError(f"{label} uses import attributes")
            target = self.resolve(src[m.end() : close], base)
            if target is None:
                statement = " ".join(src[m.start() : end].split()).rstrip(";") + ";"
                self.external[statement] = None
                edits.append((m.start(), end, ""))
            else:
                edits.append((m.start(), end, self._bind(m.group("clause"), target, label)))
        exports: dict[str, str] = {}
        for m in _EXPORT_DECL.finditer(masked):
            if m.group(2).split()[0] in ("let", "var"):
                raise InlineError(f"{label} exports a changeable variable ({m.group(3)})")
            exports[m.group(3)] = m.group(3)
            edits.append((m.start(), m.start(2), m.group(1)))
        for m in _EXPORT_LIST.finditer(masked):
            if m.group(2):
                raise InlineError(f"{label} re-exports from another file")
            exports.update({outer: inner for inner, outer in _split_names(m.group(1))})
            edits.append((m.start(), m.end(), ""))
        for m in _EXPORT_DEFAULT.finditer(masked):
            named = re.match(r"\s*(?:async\s+)?(?:function\s*\*?|class)\s+([\w$]+)", masked[m.end() :])
            if named and named.group(1) != "extends":
                exports["default"] = named.group(1)
                edits.append((m.start(), m.end(), m.group(1)))
            else:
                exports["default"] = "__default"
                edits.append((m.start(), m.end(), f"{m.group(1)}const __default ="))
        for start, end, new in sorted(edits, reverse=True):
            src = src[:start] + new + src[end:]
            masked = masked[:start] + " " * len(new) + masked[end:]
        if re.search(r"^[ \t]*(?:export\b|import\b(?!\s*[(.]))", masked, re.M):
            raise InlineError(f"{label} has an import/export form this tool does not support")
        return src.strip("\n"), exports

    def _bind(self, clause: str | None, target: Path, label: str) -> str:
        var, exported = self.add_module(target)
        if not clause:
            return ""
        out, wanted = [], []
        m = re.fullmatch(r"\s*(?:([\w$]+)\s*,?\s*)?(?:\{([^}]*)\}|\*\s*as\s+([\w$]+))?\s*", clause)
        if not m:
            raise InlineError(f"{label} has an unsupported import: {clause.strip()}")
        if m.group(1):
            wanted.append(("default", m.group(1)))
        if m.group(2):
            wanted += _split_names(m.group(2))
        if m.group(3):
            out.append(f"const {m.group(3)} = {var};")
        missing = [name for name, _ in wanted if name not in exported]
        if missing:
            raise InlineError(f"{target.name} does not export {', '.join(missing)} (needed by {label})")
        if wanted:
            names = ", ".join(a if a == b else f"{a}: {b}" for a, b in wanted)
            out.insert(0, f"const {{ {names} }} = {var};")
        return " ".join(out)


def _read(path: Path) -> str:
    text = read_workspace_text_file(path)
    if isinstance(text, TextReadFailure):
        raise InlineError(f"cannot read {path.name}: {text.reason}")
    return text.text.replace("\r\n", "\n")


def _importmap(html: str) -> dict[str, str]:
    for m in _SCRIPT.finditer(html):
        if (_attr(m.group(1), "type") or "").lower() == "importmap":
            try:
                imports = json.loads(m.group(2)).get("imports", {})
                return {str(k): str(v) for k, v in imports.items()}
            except (ValueError, AttributeError):
                return {}
    return {}


def _module_scripts(html: str) -> list[re.Match[str]]:
    visible = _COMMENT.sub(lambda m: " " * len(m.group(0)), html)
    return [
        m
        for m in _SCRIPT.finditer(visible)
        if (_attr(m.group(1), "type") or "").strip().lower() == "module"
    ]


def local_modules_in_page(page: Path) -> list[str]:
    """Local module scripts a browser blocks when this page is opened from disk."""
    try:
        html = _read(page)
    except InlineError:
        return []
    found: list[str] = []
    for m in _module_scripts(html):
        src = _attr(m.group(1), "src")
        if src is not None:
            found += [src] if src and not _REMOTE.match(src) else []
            continue
        code = m.group(2)
        masked = mask_js(code)
        for imp in _IMPORT.finditer(masked):
            spec = code[imp.end() : masked.find(imp.group("q"), imp.end())]
            found += [spec] if spec.startswith((".", "/")) else []
    return found


def inline_page(workspace: Path, page: Path) -> tuple[str, list[str], list[str]]:
    """Returns new HTML, inlined file names, and warnings."""
    html = _read(page)
    importmap = _importmap(html)
    inlined: list[str] = []
    warnings: list[str] = []
    for m in reversed(_module_scripts(html)):
        attrs, src = m.group(1), _attr(m.group(1), "src")
        if src is not None and (not src or _REMOTE.match(src)):
            continue
        bundle = _Bundle(workspace.resolve(), importmap, page.parent)
        if src is not None:
            entry = bundle.resolve(src if src.startswith(("/", ".")) else f"./{src}", page.parent)
            assert entry is not None
            code, _ = bundle.transform(_read(entry), entry.parent, entry.name)
            files = [entry, *bundle.names]
        else:
            code, _ = bundle.transform(m.group(2), page.parent, page.name)
            files = list(bundle.names)
            if not files:
                continue
        js = "\n\n".join(p for p in ["\n".join(bundle.external), *bundle.parts, code] if p)
        _check_syntax(js)
        for path in _LOCAL_LOAD.findall(js):
            warnings.append(f"The code also loads the local file {path!r}; file:// pages cannot.")
        # A literal closing tag inside a JS string would end the script element early.
        js = re.sub(r"</(script)", r"<\\/\1", js, flags=re.I)
        for name in ("src", "crossorigin", "integrity"):
            attrs = re.sub(r"\s*" + _ATTR.format(name=name), "", attrs, flags=re.I)
        attrs = re.sub(r"\s+crossorigin\b", "", attrs, flags=re.I)
        html = f"{html[: m.start()]}<script{attrs}>\n{js}\n</script>{html[m.end() :]}"
        inlined += [f.relative_to(workspace.resolve()).as_posix() for f in files]
    return html, list(dict.fromkeys(inlined)), warnings


def _check_syntax(js: str) -> None:
    node = shutil.which("node")
    if not node:
        return
    with tempfile.TemporaryDirectory(prefix="magent_inline_") as td:
        target = Path(td) / "page.mjs"
        target.write_text(js, encoding="utf-8")
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        try:
            done = subprocess.run(
                [node, "--check", str(target)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=30, **flags,
            )
        except (OSError, subprocess.TimeoutExpired):
            return
        if done.returncode:
            lines = [ln for ln in done.stderr.splitlines() if ln.strip()]
            detail = next((ln for ln in lines if "Error" in ln), lines[0] if lines else "?")
            raise InlineError(f"the combined script would not parse: {detail}")


def tool_inline_scripts(
    workspace: Path,
    path: str,
    permission: PermissionMode = PermissionMode.EDIT,
    backups: BackupStore | None = None,
) -> dict:
    if not can_write(permission):
        return {"success": False, "error": "Write denied: current permission mode is read-only."}
    blocked = protected_path_reason_resolved(workspace, path)
    if blocked:
        return {"success": False, "error": blocked, "path": path}
    try:
        page = resolve_in_workspace(workspace, path)
    except PermissionError as exc:
        return {"success": False, "error": str(exc)}
    if page.suffix.lower() not in (".html", ".htm") or not page.is_file():
        return {"success": False, "error": f"Not an HTML file in the workspace: {path}"}
    try:
        html, files, warnings = inline_page(workspace, page)
    except InlineError as exc:
        return {
            "success": False,
            "path": path,
            "error": (
                f"Cannot inline automatically: {exc}. Nothing was changed. Fix that one spot with "
                "edit_file and call inline_scripts again — do not retype whole files."
            ),
        }
    if not files:
        return {
            "success": False,
            "path": path,
            "error": "This page has no local module scripts, so file:// is not the problem.",
        }
    rel = page.relative_to(workspace.resolve()).as_posix()
    raw = page.read_bytes()
    if b"\r\n" in raw:
        html = html.replace("\n", "\r\n")
    original = read_workspace_text_file(page)
    encoding = "utf-8" if isinstance(original, TextReadFailure) else original.encoding
    had_bom = not isinstance(original, TextReadFailure) and original.had_bom
    try:
        data = html.encode(encoding)
    except UnicodeEncodeError:
        return {"success": False, "path": rel, "error": f"{rel} is {encoding}; convert it to UTF-8 first."}
    if had_bom and encoding == "utf-8":
        data = b"\xef\xbb\xbf" + data
    if backups:
        backups.backup_before_write(page, rel, "inline_scripts", created=False)
    page.write_bytes(data)
    result = {
        "success": True,
        "path": rel,
        "inlined": files,
        "note": (
            f"{rel} now contains {', '.join(files)} and works from file://. Those files are kept on "
            f"disk but {rel} no longer loads them: make later code changes in {rel}."
        ),
    }
    if warnings:
        result["warnings"] = warnings
    return result


# --- Turn guidance ---------------------------------------------------------------


_FILE_URL_SIGNALS = (
    "file://",
    # How browsers report a module blocked on a file:// page; users paste these, not the URL.
    "cross-origin request blocked",
    "cross origin request blocked",
    "blocked by cors policy",
    "from origin 'null'",
    "same origin policy disallows",
    "cors request not http",
)


def _file_url(user_text: str) -> bool:
    low = user_text.lower()
    return any(s in low for s in _FILE_URL_SIGNALS)


def blocked_pages(workspace: Path, user_text: str) -> dict[str, list[str]]:
    """Pages this message is about that cannot run from disk: {page: blocked scripts}."""
    pages = sorted(workspace.glob("*.html"))
    named = [p for p in pages if p.name.lower() in user_text.lower()]
    return {p.name: mods for p in named or pages[:5] if (mods := local_modules_in_page(p))}


def file_url_turn_suffix(workspace: Path, user_text: str) -> str:
    """Known cause, known one-call fix: say so instead of letting the model search."""
    if not _file_url(user_text):
        return ""
    pages = blocked_pages(workspace, user_text)
    if not pages:
        return ""
    page, mods = next(iter(pages.items()))
    return (
        "\n\n---\n"
        f"[mAgent file://] {page} is opened from disk (file://), where browsers block local ES "
        f"modules ({', '.join(mods)}), so its script never runs. First call: "
        f'inline_scripts(path="{page}"). It merges the existing files in one step — never retype '
        "their code with edit_file or write_file. Then look for further errors only if needed."
    )


def file_url_gate_nudge(workspace: Path, user_text: str) -> str | None:
    """Turn-end check: smoke tests use http:// and cannot see this failure."""
    if not _file_url(user_text):
        return None
    pages = blocked_pages(workspace, user_text)
    if not pages:
        return None
    page, mods = next(iter(pages.items()))
    return (
        f"Not fixed yet: the user opens {page} via file://, where {', '.join(mods)} is still blocked. "
        f'Call inline_scripts(path="{page}") now.'
    )
