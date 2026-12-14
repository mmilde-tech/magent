# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Report Python packages required to run the mAgent test suite.

Exit 0 when every import succeeds. Exit 1 and print the missing packages otherwise.

    python scripts/check_test_env.py
    pip install -r requirements.txt -r requirements-dev.txt
"""

from __future__ import annotations

import importlib
import sys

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


def main() -> int:
    missing = missing_packages()
    if not missing:
        print(f"Test environment OK ({len(_REQUIRED)} packages import).")
        return 0
    print(
        "Missing packages — these tests cannot run until they are installed:",
        file=sys.stderr,
    )
    for name in missing:
        print(f"  {name}", file=sys.stderr)
    print(
        "Install: pip install -r requirements.txt -r requirements-dev.txt",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
