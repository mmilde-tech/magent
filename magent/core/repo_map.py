# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Ranked repo map: which files a task is probably about, with their symbols.

Files are scored by word rarity (BM25), so a word found everywhere counts little, long files
get no advantage, and matches in paths and symbol names count more than matches in text.
"""

from __future__ import annotations

import ast
import math
import os
import re
import warnings
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from magent.tools.file_outline import file_symbols
from magent.tools.outline import _CSS_RULE, _HTML_ID, _HTML_TAG, _JS_DECL
from magent.tools.path_ignore import load_gitignore_rules, should_skip_file, should_skip_walk_dir

_SKIP_DIRS = {"venv", "dist", "build", "target", "vendor", "out", "coverage"}
_SCRIPT_SUFFIXES = (".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs", ".vue", ".svelte")
# One pattern is enough to list names in the C-like and scripting languages below.
_GENERIC_SUFFIXES = (
    ".go", ".rs", ".java", ".kt", ".cs", ".php", ".rb", ".swift", ".c", ".h", ".cc", ".cpp", ".hpp",
)
_CODE_SUFFIXES = {".html", ".htm", ".css", ".scss", ".py", *_SCRIPT_SUFFIXES, *_GENERIC_SUFFIXES}
_GENERIC_DECL = re.compile(
    r"^[ \t]*(?:(?:pub(?:\([^)]*\))?|public|private|protected|internal|static|final|abstract|"
    r"sealed|open|override|async|export|default|partial|data)\s+)*"
    r"(?:class|interface|struct|enum|trait|type|record|object|module|protocol|"
    r"func(?:\s*\([^)]*\))?|fn|fun|function|def)\s+(?:self\.)?([A-Za-z_]\w*)",
    re.M,
)
_MAX_FILE_BYTES = 600_000
_MAX_SYMBOLS = 200
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
_TEST_PATH = re.compile(r"(?:^|/)(?:tests?|__tests__|specs?|fixtures)/|(?:^|/)test_|[._](?:test|spec)\.", re.I)
_STOP = frozenset(
    """a an and any are as at be been but by can do does doing for from get had has have how i if in
    into is it its just let like make me more my new no not now of on one only or our out please
    should so some still than that the their them then there these they this to too up us use used
    using very was way we were what when where which while who why will with would you your
    after before all also could
    add bug change code fix file files issue problem self return none true false def function
    const var import error""".split()
)


def collect_source_files(workspace: Path, *, scan_cap: int = 6000) -> list[Path]:
    root = workspace.resolve()
    rules = load_gitignore_rules(root)
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        parent = Path(dirpath).relative_to(root).as_posix()
        parent = "" if parent == "." else parent
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in _SKIP_DIRS
            and not d.startswith(".")
            and not should_skip_walk_dir(d, parent, rules)
        )
        for name in sorted(filenames):
            fp = Path(dirpath) / name
            if fp.suffix.lower() not in _CODE_SUFFIXES or ".min." in name.lower():
                continue
            if should_skip_file(f"{parent}/{name}".lstrip("/"), rules):
                continue
            try:
                fp.resolve().relative_to(root)
            except (ValueError, OSError):
                continue
            out.append(fp)
            if len(out) >= scan_cap:
                return out
    return out


def extract_symbols(text: str, suffix: str) -> list[str]:
    return [name for name, _line in _symbols(text, suffix)]


def _symbols(text: str, suffix: str) -> list[tuple[str, int]]:
    """(symbol, line) in file order, without repeats."""
    suf = suffix.lower()
    found: list[tuple[str, int]] = []
    if suf == ".py":
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # the project's own style warnings
                tree = ast.parse(text)
        except (SyntaxError, ValueError):
            return []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found.append((f"def {node.name}", node.lineno))
            elif isinstance(node, ast.ClassDef):
                found.append((f"class {node.name}", node.lineno))
        found.sort(key=lambda s: s[1])
    elif suf in (".css", ".scss"):
        for n, line in enumerate(text.splitlines(), 1):
            if m := _CSS_RULE.match(line):
                found.append((m.group(1).strip(), n))
    else:
        if suf in (".html", ".htm"):
            hits = [(m.start(), f"id:{m.group(1)}") for m in _HTML_ID.finditer(text)]
            hits += [(m.start(), f"<{m.group(1).lower()}>") for m in _HTML_TAG.finditer(text)]
        else:
            rx = _JS_DECL if suf in _SCRIPT_SUFFIXES else _GENERIC_DECL
            hits = [
                (m.end(), name) for m in rx.finditer(text) if (name := next(filter(None, m.groups()), ""))
            ]
        pos = line_no = 0
        for at, name in sorted(hits):
            line_no += text.count("\n", pos, at)
            pos = at
            found.append((name, line_no + 1))
    first: dict[str, int] = {}
    for name, line in found:
        first.setdefault(name, line)
    return list(first.items())[:_MAX_SYMBOLS]


def _stem(word: str) -> str:
    """Crude on purpose: both sides of a comparison go through it."""
    for end in ("ing", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 3 and not word.endswith("ss"):
            word = word[: -len(end)]
            break
    if len(word) > 4 and word[-1] == word[-2]:  # stopp(ed) -> stop
        word = word[:-1]
    return word[:-1] if len(word) > 3 and word[-1] in "ey" else word


def _terms(text: str) -> list[str]:
    """Words of prose and of snake_case / camelCase names."""
    words = (m.group(0).lower() for m in _PART.finditer(text))
    return [_stem(w) for w in words if len(w) > 2 and w not in _STOP]


@dataclass(frozen=True)
class _FileIndex:
    body: Counter[str]
    length: int
    names: frozenset[str]  # words in symbol names
    path: frozenset[str]  # words in the path
    symbols: tuple[tuple[str, int], ...]
    outline: tuple[tuple[str, int], ...]  # what the map shows: no nested helpers
    idents: frozenset[str]
    lines: int


@lru_cache(maxsize=8000)
def _index(path: str, rel: str, mtime_ns: int, size: int) -> _FileIndex:
    text = ""
    if size <= _MAX_FILE_BYTES:
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    if len(text) > 5000 and len(text) / (text.count("\n") + 1) > 400:
        text = ""  # generated or minified
    symbols = tuple(_symbols(text, Path(path).suffix))
    body = Counter(_terms(text))
    return _FileIndex(
        body=body,
        length=sum(body.values()),
        names=frozenset(_terms(" ".join(s for s, _ in symbols if not s.startswith("<")))),
        path=frozenset(_terms(rel)),
        symbols=symbols,
        outline=tuple((s.name, s.start) for s in file_symbols(text, Path(path).suffix)) or symbols,
        idents=frozenset(_IDENT.findall(text)),
        lines=text.count("\n") + 1,
    )


_CODE_ONLY = (".py", *_SCRIPT_SUFFIXES, *_GENERIC_SUFFIXES)


def _uses(indexes: dict[str, _FileIndex]) -> dict[str, list[str]]:
    """For each code file: other files whose top-level names it mentions, most names first."""
    owners: dict[str, set[str]] = {}
    for rel, idx in indexes.items():
        if rel.endswith(_CODE_ONLY):
            for name, _line in idx.outline:
                if len(name) > 3 and "." not in name:
                    owners.setdefault(name, set()).add(rel)
    unique = {name: next(iter(files)) for name, files in owners.items() if len(files) == 1}
    out: dict[str, list[str]] = {}
    for rel, idx in indexes.items():
        if not rel.endswith((*_CODE_ONLY, ".html", ".htm")):
            continue
        by_file: dict[str, list[str]] = {}
        for name in sorted(idx.idents & unique.keys()):
            if unique[name] != rel:
                by_file.setdefault(unique[name], []).append(name)
        out[rel] = [
            f"{other} ({', '.join(names[:4])}{', …' if len(names) > 4 else ''})"
            for other, names in sorted(by_file.items(), key=lambda kv: -len(kv[1]))[:5]
        ]
    return out


def _indexes(workspace: Path, files: list[Path]) -> dict[str, _FileIndex]:
    root = workspace.resolve()
    out: dict[str, _FileIndex] = {}
    for fp in files:
        try:
            full = fp if fp.is_relative_to(root) else fp.resolve()
            rel = full.relative_to(root).as_posix()
            st = full.stat()
        except (OSError, ValueError):
            continue
        out[rel] = _index(str(full), rel, st.st_mtime_ns, st.st_size)
    return out


def _bare(symbol: str) -> str:
    return symbol.split()[-1].removeprefix("id:").lstrip(".#").lower()


def _score(indexes: dict[str, _FileIndex], asked: str) -> dict[str, float]:
    terms = set(_terms(asked))
    asked_l = asked.replace("\\", "/").lower()
    # Names the user typed as code (handleSlider, read_file), not plain words.
    idents = {
        w.lower() for w in _IDENT.findall(asked) if "_" in w.strip("_") or re.search(r"[a-z][A-Z]", w)
    }
    wants_tests = "test" in terms
    total = max(1, len(indexes))
    avg_len = sum(i.length for i in indexes.values()) / total or 1.0
    rarity = {}
    for t in terms:
        df = sum(t in i.body or t in i.path for i in indexes.values())
        rarity[t] = math.log(1 + (total - df + 0.5) / (df + 0.5))
    scores: dict[str, float] = {}
    for rel, idx in indexes.items():
        s = 0.0
        for t in terms:
            if tf := idx.body.get(t, 0):
                s += rarity[t] * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * idx.length / avg_len))
            s += rarity[t] * (2.0 * (t in idx.path) + (t in idx.names))
        if not wants_tests and _TEST_PATH.search(rel):
            s *= 0.4
        if idents and not idents.isdisjoint(_bare(n) for n, _ in idx.symbols):
            s += 30.0
        name = rel.rsplit("/", 1)[-1].lower()
        if re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", asked_l):
            s += 60.0 if rel.lower() in asked_l else 40.0
        scores[rel] = s
    return scores


def score_files(
    workspace: Path,
    files: list[Path],
    *,
    user_text: str,
    query: str | None = None,
) -> dict[str, float]:
    return _score(_indexes(workspace, files), f"{user_text} {query or ''}")


def build_repo_map_text(
    workspace: Path,
    *,
    user_text: str = "",
    query: str | None = None,
    max_files: int = 12,
    max_chars: int = 5500,
) -> str:
    indexes = _indexes(workspace, collect_source_files(workspace))
    if not indexes:
        return "(no source files found in workspace)"
    asked = f"{user_text} {query or ''}"
    terms = set(_terms(asked))
    scores = _score(indexes, asked)
    ranked = sorted(scores, key=lambda rel: (-scores[rel], rel))[: max(1, max_files)]
    # Far behind the best match is noise that costs context.
    floor = scores[ranked[0]] * (0.25 if len(indexes) > 25 else 0.0)
    ranked = [rel for rel in ranked if scores[rel] >= floor]

    # A small project fits whole, so the model need not open files to learn what is in them.
    per_file = 40 if len(ranked) <= 12 and len(indexes) <= 25 else 14
    uses = _uses(indexes) if len(indexes) <= 400 else {}
    lines = ["# repo_map (best match first; name:line — read_file(path, symbol=name) for one part)"]
    if query:
        lines.append(f"# query: {query.strip()[:120]}")
    lines += [f"# workspace files scanned: {len(indexes)}", ""]
    for rel in ranked:
        syms = indexes[rel].outline
        # Symbols that share a word with the task first, then file order.
        show = sorted(syms, key=lambda s: -len(terms.intersection(_terms(s[0]))))[:per_file]
        lines.append(f"## {rel} ({indexes[rel].lines} lines)")
        if show:
            more = f", … +{len(syms) - len(show)} more" if len(syms) > len(show) else ""
            lines.append("  " + ", ".join(f"{n}:{ln}" for n, ln in show) + more)
        if uses.get(rel):
            lines.append("  uses " + "; ".join(uses[rel]))
        if sum(len(x) + 1 for x in lines) >= max_chars:
            lines.append("… (truncated — call repo_map with a narrower query)")
            break
    out = "\n".join(lines).strip()
    if len(out) > max_chars:
        out = out[: max_chars - 40].rstrip() + "\n… (char cap)"
    return out
