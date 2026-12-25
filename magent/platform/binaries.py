# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Executable names and lookup (``.exe`` / ``.cmd`` on Windows, plain names elsewhere)."""

from __future__ import annotations

import os
from pathlib import Path

from magent import platform as _plat


def exe_name(name: str) -> str:
    """``llama-server`` → ``llama-server.exe`` on Windows."""
    if _plat.is_windows() and not name.lower().endswith(".exe"):
        return f"{name}.exe"
    return name


def venv_python(venv: Path) -> Path | None:
    """Interpreter of a virtualenv (``Scripts\\python.exe`` or ``bin/python3``), if it exists."""
    for sub in ("Scripts/python.exe", "Scripts/python", "bin/python3", "bin/python"):
        candidate = venv / sub
        if candidate.is_file():
            return candidate
    return None


def tool_candidates(bin_dir: Path, name: str) -> list[Path]:
    """Files that may hold tool ``name`` inside ``bin_dir`` (e.g. ``node_modules/.bin``)."""
    if _plat.is_windows():
        return [bin_dir / f"{name}.cmd", bin_dir / f"{name}.exe", bin_dir / name]
    return [bin_dir / name]


def is_batch_file(path: str) -> bool:
    """Windows ``.cmd`` / ``.bat`` shims (npx, uvx …) must run through ``cmd.exe``."""
    return _plat.is_windows() and path.lower().endswith((".cmd", ".bat"))


def cmd_exe() -> str:
    return os.environ.get("COMSPEC", "cmd.exe")
