# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Find names the code uses but nothing defines (a typo, or a renamed function).

A syntax check accepts ``helper(1)`` when no ``helper`` exists. Both checks here prefer silence
to a false alarm: anything that could come from outside the scanned files is not reported.
"""

from __future__ import annotations

import builtins
import difflib
import re
import symtable
import warnings
from pathlib import Path

from magent.security.protected_paths import normalize_rel_path

_JS = (".js", ".mjs", ".cjs")
_HTML = (".html", ".htm")
_MAX_FILES = 300
_MAX_BYTES = 3_000_000

_PY_MODULE_NAMES = set(dir(builtins)) | {
    "__file__", "__path__", "__builtins__", "__annotations__", "__class__", "__module__",
    "__qualname__", "WindowsError", "reveal_type",
}  # fmt: skip

_IDENT = re.compile(r"(?<![\w$#])([A-Za-z_$][\w$]*)")
_OPEN_PAREN = re.compile(r"\s*\(")
_GLOBAL_ASSIGN = re.compile(r"\b(?:window|globalThis|self|global)\s*\.\s*([A-Za-z_$][\w$]*)\s*=(?!=)")
_REMOTE_SCRIPT = re.compile(r"""<script\b[^>]*\bsrc\s*=\s*["']?(?:https?:)?//""", re.I)
_JS_KEYWORDS = set(
    """if for while switch catch function return typeof new delete void in of instanceof do else
    case throw await async yield with super import class extends static get set let const var this
    constructor true false null undefined default export break continue try finally debugger""".split()
)
_JS_GLOBALS = set(
    """Array ArrayBuffer BigInt BigInt64Array BigUint64Array Boolean DataView Date Error EvalError
    Float32Array Float64Array Function Infinity Int16Array Int32Array Int8Array Intl Iterator JSON Map
    Math NaN Number Object Promise Proxy RangeError ReferenceError Reflect RegExp Set
    SharedArrayBuffer String Symbol SyntaxError TypeError URIError Uint16Array Uint32Array
    Uint8Array Uint8ClampedArray WeakMap WeakRef WeakSet AggregateError FinalizationRegistry
    decodeURI decodeURIComponent encodeURI encodeURIComponent escape unescape eval isFinite isNaN
    parseFloat parseInt alert confirm prompt print fetch atob btoa setTimeout setInterval
    setImmediate clearTimeout clearInterval clearImmediate queueMicrotask structuredClone
    requestAnimationFrame cancelAnimationFrame requestIdleCallback cancelIdleCallback
    getComputedStyle getSelection matchMedia open close focus blur stop scroll scrollTo scrollBy
    moveTo moveBy resizeTo resizeBy postMessage addEventListener removeEventListener dispatchEvent
    createImageBitmap reportError importScripts showOpenFilePicker showSaveFilePicker
    showDirectoryPicker getScreenDetails arguments require define registerProcessor
    registerPaint describe it test expect beforeEach afterEach beforeAll afterAll before after suite
    assert gc""".split()
)


def undefined_names(workspace: Path, rel_path: str) -> dict[str, int]:
    """``{name: first line}`` used in this file but defined nowhere; {} when unsure."""
    rel = normalize_rel_path(rel_path) or ""
    path = workspace / rel
    suffix = path.suffix.lower()
    try:
        if suffix == ".py":
            return _python(path.read_text(encoding="utf-8"))
        if suffix in _JS or suffix in _HTML:
            return _javascript(workspace, path)
    except (OSError, UnicodeDecodeError, ValueError, SyntaxError, RecursionError):
        pass
    return {}


def names_called(text: str, suffix: str) -> set[str]:
    """Names this text already used, so an edit is blamed only for what it adds."""
    suffix = suffix.lower()
    try:
        if suffix == ".py":
            return set(_python(text))
        if suffix in _JS or suffix in _HTML:
            return set(_js_uses(_script_code(text, suffix))[0])
    except (ValueError, SyntaxError, RecursionError):
        pass
    return set()


def _python(text: str) -> dict[str, int]:
    # These make names appear at run time, or handle their absence on purpose.
    if re.search(r"import\s+\*|\bglobals\(\)|\bexec\(|NameError|builtins\.", text):
        return {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        top = symtable.symtable(text, "<file>", "exec")
    defined = set(_PY_MODULE_NAMES)
    used: set[str] = set()

    def walk(table: symtable.SymbolTable) -> None:
        module = table.get_type() == "module"
        for sym in table.get_symbols():
            bound = sym.is_assigned() or sym.is_imported() or sym.is_namespace()
            if bound and (module or sym.is_declared_global()):
                defined.add(sym.get_name())
            elif sym.is_referenced() and (module or sym.is_global()):
                used.add(sym.get_name())
        for child in table.get_children():
            walk(child)

    walk(top)
    found: dict[str, int] = {}
    for name in used - defined:
        m = re.search(rf"(?<![\w.]){re.escape(name)}\b", text)
        found[name] = text.count("\n", 0, m.start()) + 1 if m else 1
    return found


def _script_code(text: str, suffix: str) -> str:
    """Masked script text at its original offsets, so line numbers stay right."""
    from magent.tools.inline_scripts import _SCRIPT, _attr, mask_js

    if suffix not in _HTML:
        return mask_js(text)
    out = re.sub(r"[^\n]", " ", text)
    for m in _SCRIPT.finditer(text):
        kind = (_attr(m.group(1), "type") or "").lower()
        if kind in ("", "module", "text/javascript", "application/javascript"):
            out = out[: m.start(2)] + mask_js(m.group(2)) + out[m.end(2) :]
    return out


def _closing_paren(code: str, at: int) -> int:
    depth = 0
    for k in range(at, min(len(code), at + 20_000)):
        if code[k] == "(":
            depth += 1
        elif code[k] == ")":
            depth -= 1
            if not depth:
                return k
    return -1


def _js_uses(code: str) -> tuple[dict[str, int], set[str]]:
    """(plain calls with their offset, names that appear in any other role)."""
    calls: dict[str, int] = {}
    known = set(_GLOBAL_ASSIGN.findall(code))
    for m in _IDENT.finditer(code):
        name, at = m.group(1), m.start()
        if name in _JS_KEYWORDS:
            continue
        before = code[max(0, at - 40) : at].rstrip()
        if before.endswith(".") and not before.endswith("..."):
            continue  # a member of something, not a free name
        opens = _OPEN_PAREN.match(code, m.end())
        if not opens or re.search(r"\bfunction\s*\*?$", before):
            known.add(name)
            continue
        close = _closing_paren(code, opens.end() - 1)
        if close < 0 or code[close + 1 : close + 40].lstrip().startswith("{"):
            known.add(name)  # a method definition: name(...) {
        else:
            calls.setdefault(name, at)
    return calls, known


def _javascript(workspace: Path, path: Path) -> dict[str, int]:
    from magent.core.repo_map import collect_source_files

    files = [p for p in collect_source_files(workspace) if p.suffix.lower() in (*_JS, *_HTML)]
    if path.resolve() not in {p.resolve() for p in files}:
        files.append(path)
    if len(files) > _MAX_FILES or sum(p.stat().st_size for p in files) > _MAX_BYTES:
        return {}
    known: set[str] = set()
    outside = False  # some code is loaded that cannot be read here
    calls: dict[str, int] = {}
    own_code = ""
    for file in files:
        text = file.read_text(encoding="utf-8", errors="replace")
        suffix = file.suffix.lower()
        if suffix in _HTML and _REMOTE_SCRIPT.search(text):
            outside = True
        if ".min." in file.name:
            outside = True
            continue
        code = _script_code(text, suffix)
        file_calls, file_known = _js_uses(code)
        known |= file_known
        if file.resolve() == path.resolve():
            calls, own_code = file_calls, code
    found: dict[str, int] = {}
    for name, at in calls.items():
        if name in known or name in _JS_GLOBALS:
            continue
        # Browsers have hundreds of built-in classes, and a library on the page can add anything:
        # there only a near miss of one of our own names is certain enough.
        if (outside or name[0].isupper()) and not similar_name(name, known):
            continue
        found[name] = own_code.count("\n", 0, at) + 1
    return found


def similar_name(name: str, known: set[str]) -> str:
    return next(iter(difflib.get_close_matches(name, known, n=1, cutoff=0.8)), "")


def new_undefined_names(
    workspace: Path, rel_path: str, before_text: str | None
) -> dict[str, dict[str, int]]:
    """Undefined names this edit caused: in the file, and in files that used what it removed."""
    from magent.tools.file_outline import file_symbols

    rel = normalize_rel_path(rel_path) or rel_path.replace("\\", "/")
    path = workspace / rel
    suffix = path.suffix.lower()
    if suffix not in (".py", *_JS, *_HTML):
        return {}
    had = names_called(before_text, suffix) if before_text else set()
    here = {n: ln for n, ln in undefined_names(workspace, rel).items() if n not in had}
    out = {rel: here} if here else {}
    if suffix == ".py" or not before_text:
        return out
    try:
        after = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    removed = {s.name for s in file_symbols(before_text, suffix)} - {
        s.name for s in file_symbols(after, suffix)
    }
    if not removed:
        return out
    from magent.core.repo_map import collect_source_files

    for file in collect_source_files(workspace)[:_MAX_FILES]:
        if file.suffix.lower() not in (*_JS, *_HTML):
            continue
        other = file.relative_to(workspace).as_posix()
        text = file.read_text(encoding="utf-8", errors="replace")
        if any(name in text for name in removed):
            hit = {n: ln for n, ln in undefined_names(workspace, other).items() if n in removed}
            if hit:
                out[other] = {**out.get(other, {}), **hit}
    return out


def describe(found: dict[str, dict[str, int]]) -> str:
    return "; ".join(
        f"{path} line {line}: {name}" for path, names in found.items() for name, line in names.items()
    )
