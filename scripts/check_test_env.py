# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Report Python packages required to run the mAgent test suite.

Exit 0 when every package imports in a version requirements*.txt allows. Exit 1 and print the
missing or outdated packages otherwise.

    python scripts/check_test_env.py
    pip install -r requirements.txt -r requirements-dev.txt
"""

from __future__ import annotations

import importlib
import importlib.metadata
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Distribution name -> import name. Keep this aligned with requirements*.txt.
_REQUIRED = (
    ("openai", "openai"),
    ("rich", "rich"),
    ("prompt_toolkit", "prompt_toolkit"),
    ("textual", "textual"),
    ("pyyaml", "yaml"),
    ("playwright", "playwright"),
    ("pillow", "PIL"),
    ("pytest", "pytest"),
    ("markdown", "markdown"),
)


def missing_packages() -> list[str]:
    missing: list[str] = []
    for dist, module in _REQUIRED:
        try:
            importlib.import_module(module)
        except ImportError:
            missing.append(dist)
    return missing


def wrong_versions() -> list[str]:
    """Installed packages outside the range in requirements*.txt."""
    try:
        from packaging.requirements import InvalidRequirement, Requirement
    except ImportError:  # comes with pytest, which is reported as missing then
        return []
    wrong: list[str] = []
    for name in ("requirements.txt", "requirements-dev.txt"):
        for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            try:
                req = Requirement(line)
                have = importlib.metadata.version(req.name)
            except (InvalidRequirement, importlib.metadata.PackageNotFoundError):
                continue
            if not req.specifier.contains(have, prereleases=True):
                wrong.append(f"{req.name} {have} (needs {req.specifier})")
    return wrong


def main() -> int:
    missing = missing_packages() + wrong_versions()
    if not missing:
        print(f"Test environment OK ({len(_REQUIRED)} packages import).")
        return 0
    print(
        f"Missing or outdated packages in {sys.executable}:",
        file=sys.stderr,
    )
    for name in missing:
        print(f"  {name}", file=sys.stderr)
    print(
        f'Install: "{sys.executable}" -m pip install -r requirements.txt -r requirements-dev.txt',
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
