# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Which code never ran? From Chromium's block coverage, back from a call to the first block skipped.

"getContext was never called" leaves a small model guessing; "createRuntime is called only at
js/ui.js:55 inside `if (this.runtime) {` (line 52), and that block never ran" does not.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

_MAX_DEPTH = 4


@dataclass
class _Script:
    rel: str
    text: str
    ranges: list[tuple[int, int, int]]  # start, end, count; outer before inner
    functions: list[tuple[str, int, int, int]]  # name, start, end, count

    def ran(self, pos: int) -> bool:
        count = 1
        for start, end, n in self.ranges:
            if start <= pos < end:
                count = n  # later = inner
        return count > 0

    def line(self, pos: int) -> int:
        return self.text.count("\n", 0, pos) + 1

    def code(self, pos: int) -> str:
        start = self.text.rfind("\n", 0, pos) + 1
        end = self.text.find("\n", pos)
        return self.text[start : end if end >= 0 else None].strip()[:120]

    def where(self, pos: int) -> str:
        return f"{self.rel}:{self.line(pos)}"

    def function_at(self, pos: int) -> tuple[str, int, int, int] | None:
        inner = None
        for fn in self.functions:
            if fn[1] <= pos < fn[2] and fn[1] > 0 and (inner is None or fn[1] >= inner[1]):
                inner = fn
        return inner

    def skipped_block(self, pos: int) -> int | None:
        """Start of the outermost block that never ran around ``pos``, inside a function that ran."""
        fn = self.function_at(pos)
        for start, end, n in self.ranges:
            if n == 0 and start <= pos < end and (fn is None or start > fn[1]):
                return start
        return None


def load_scripts(workspace: Path, coverage: list[dict[str, Any]]) -> list[_Script]:
    root = workspace.resolve()
    out: list[_Script] = []
    for entry in coverage:
        path = unquote(urlparse(entry.get("url") or "").path).lstrip("/")
        if not path.endswith((".js", ".mjs")):
            continue  # inline scripts: offsets are relative to the tag, not the file
        file = (root / path).resolve()
        if root not in file.parents or not file.is_file():
            continue
        ranges: list[tuple[int, int, int]] = []
        functions: list[tuple[str, int, int, int]] = []
        for fn in entry.get("functions") or []:
            rs = fn.get("ranges") or []
            if not rs:
                continue
            first = rs[0]
            name = (fn.get("functionName") or "").split(".")[-1]
            functions.append((name, first["startOffset"], first["endOffset"], first["count"]))
            ranges += [(r["startOffset"], r["endOffset"], r["count"]) for r in rs]
        ranges.sort(key=lambda r: (r[0], -r[1]))
        # Offsets count every character: keep \r\n as it is on disk.
        with file.open(encoding="utf-8", errors="replace", newline="") as fh:
            text = fh.read()
        out.append(_Script(path, text, ranges, functions))
    return out


def _defined_name(script: _Script, fn: tuple[str, int, int, int]) -> str:
    if fn[0]:
        return fn[0]
    head = script.text[max(0, fn[1] - 120) : fn[1] + 40]
    m = re.search(r"([A-Za-z_$][\w$]*)\s*[:=]\s*(?:async\s+)?(?:function\b[^(]*)?\(?[^)]*\)?\s*(?:=>)?\s*$", head[:120])
    if m:
        return m.group(1)
    m = re.search(r"function\s+([A-Za-z_$][\w$]*)", head)
    return m.group(1) if m else ""


def _explain(scripts: list[_Script], script: _Script, pos: int, depth: int, seen: set[str]) -> list[str]:
    block = script.skipped_block(pos)
    if block is not None:
        return [
            f"{script.where(pos)} `{script.code(pos)}` is inside the block that starts at "
            f"{script.where(block)} `{script.code(block)}`, and that block never ran."
        ]
    fn = script.function_at(pos)
    if fn is None or fn[3] > 0:
        return []
    name = _defined_name(script, fn)
    if not name or name in seen or depth >= _MAX_DEPTH:
        return [f"{script.where(pos)} is in a function that never ran."]
    seen.add(name)
    calls = [
        (s, m.start())
        for s in scripts
        for m in re.finditer(rf"(?<![\w$]){re.escape(name)}\s*\(", s.text)
        if not (s is script and fn[1] <= m.start() < fn[1] + len(name) + 40)
        and not re.search(r"(?:function\s*|[=:]\s*function\s*)$", s.text[max(0, m.start() - 30) : m.start()])
    ]
    calls = [c for c in calls if not re.match(r"\s*\([^)]*\)\s*\{", c[0].text[c[1] + len(name) :])]
    lines = [f"{name}() ({script.where(fn[1])}) never ran."]
    if not calls:
        return lines + [f"Nothing calls {name}()."]
    sites = ", ".join(f"{s.where(p)} `{s.code(p)}`" for s, p in calls[:3])
    lines.append(f"It is called at {sites}.")
    for s, p in calls[:2]:
        lines += _explain(scripts, s, p, depth + 1, seen)
    return lines


def never_ran(scripts: list[_Script], pattern: str) -> str:
    """Why no call matching ``pattern`` ran: the chain back to the first block that was skipped."""
    for script in scripts:
        for m in re.finditer(pattern, script.text):
            if not script.ran(m.start()):
                lines = [f"{script.where(m.start())} `{script.code(m.start())}` never ran."]
                lines += _explain(scripts, script, m.start(), 0, set())
                return " ".join(lines)
    return ""
