# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""One-shot import rewrite for the Phase 1 package move (V1_LAUNCH_PLAN.md §1.1).

Rewrites absolute imports of the old top-level modules to the ``magent`` package:

    from core.x import y        -> from magent.core.x import y
    from core import x          -> from magent.core import x
    import core.x as y          -> import magent.core.x as y
    import config [as c]        -> from magent import config [as c]
    from config import X        -> from magent.config import X
    "core.x.attr" (mock paths)  -> "magent.core.x.attr"   (only when core/x.py exists)
    "config.NAME"               -> "magent.config.NAME"

Value-copy semantics of ``from config import NAME`` are kept on purpose (only the module path changes).

Usage: python scripts/dev/rewrite_imports.py [--check] PATH...
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PACKAGES = ("core", "tools", "security", "interface", "memory", "evals")
MODULES = ("config", "main")
NAMES = PACKAGES + MODULES
_ALT = "|".join(NAMES)

_FROM_RE = re.compile(rf"^(?P<ind>[ \t]*)from (?P<mod>(?:{_ALT})(?:\.[A-Za-z_][\w.]*)?) import ", re.M)
_IMPORT_DOTTED_RE = re.compile(
    rf"^(?P<ind>[ \t]*)import (?P<mod>(?:{'|'.join(PACKAGES)})\.[A-Za-z_][\w.]*) as ", re.M
)
_IMPORT_BARE_RE = re.compile(rf"^(?P<ind>[ \t]*)import (?P<mod>{_ALT})(?P<rest>[ \t]+as[ \t]+\w+)?[ \t]*$", re.M)
_STRING_RE = re.compile(rf"(?P<q>[\"'])(?P<path>(?:{_ALT})\.[A-Za-z_][\w.]*)(?P=q)")


def _module_exists(pkg_root: Path, dotted: str) -> bool:
    parts = dotted.split(".")
    path = pkg_root.joinpath(*parts)
    return path.with_suffix(".py").is_file() or (path / "__init__.py").is_file()


_CONFIG_NAMES: set[str] | None = None


def _config_names(pkg_root: Path) -> set[str]:
    """Top-level names defined in config.py (so ``"config.json"`` is left alone)."""
    global _CONFIG_NAMES
    if _CONFIG_NAMES is None:
        src = (pkg_root / "config.py").read_text(encoding="utf-8")
        _CONFIG_NAMES = set(re.findall(r"^(?:def |class )?([A-Za-z_]\w*)\s*[(:=]", src, re.M))
    return _CONFIG_NAMES


def _rewrite_string(pkg_root: Path, m: re.Match[str]) -> str:
    q, path = m.group("q"), m.group("path")
    head = path.split(".", 1)[0]
    if head == "config":
        attr = path.split(".")[1]
        if attr in _config_names(pkg_root):
            return f"{q}magent.{path}{q}"
        return m.group(0)
    if head == "main":
        return m.group(0)
    parts = path.split(".")
    # Longest prefix that is a real module; the rest is an attribute path.
    for i in range(len(parts), 0, -1):
        if _module_exists(pkg_root, ".".join(parts[:i])):
            return f"{q}magent.{path}{q}"
    return m.group(0)


def rewrite_text(text: str, pkg_root: Path) -> str:
    text = _FROM_RE.sub(lambda m: f"{m.group('ind')}from magent.{m.group('mod')} import ", text)
    text = _IMPORT_DOTTED_RE.sub(lambda m: f"{m.group('ind')}import magent.{m.group('mod')} as ", text)

    def _bare(m: re.Match[str]) -> str:
        return f"{m.group('ind')}from magent import {m.group('mod')}{m.group('rest') or ''}"

    text = _IMPORT_BARE_RE.sub(_bare, text)
    text = _STRING_RE.sub(lambda m: _rewrite_string(pkg_root, m), text)
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="list files that would change")
    ap.add_argument("--pkg-root", default=None, help="folder holding core/, tools/ … (default: ./magent)")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args(argv)
    pkg_root = Path(args.pkg_root or "magent").resolve()
    changed = 0
    for raw in args.paths:
        root = Path(raw)
        files = [root] if root.is_file() else sorted(root.rglob("*.py"))
        for f in files:
            if any(p in (".venv", "__pycache__", "fixtures", "node_modules") for p in f.parts):
                continue
            # Mid-size eval tasks run against a pinned pre-0.3 commit: their checks keep the old imports.
            if "mid" in f.parts and f.name != "materialize.py":
                continue
            if f.resolve() == Path(__file__).resolve():
                continue
            old = f.read_text(encoding="utf-8")
            new = rewrite_text(old, pkg_root)
            if new != old:
                changed += 1
                if args.check:
                    print(f)
                else:
                    f.write_text(new, encoding="utf-8", newline="")
    print(f"{'would change' if args.check else 'changed'}: {changed} files", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
