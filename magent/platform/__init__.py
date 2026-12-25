# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""The only place in mAgent that asks which operating system it runs on.

Everything OS-specific (process trees, ports, shells, user env, clipboard, executable names) lives in the
modules of this package. The rest of the code calls these helpers and never tests ``sys.platform`` /
``os.name`` itself — ``tests/test_platform_guard.py`` enforces that.

The checks are functions (not constants) so tests can patch one place: ``magent.platform.system``.
"""

from __future__ import annotations

import sys

WINDOWS = "windows"
MACOS = "macos"
LINUX = "linux"


def system() -> str:
    """``"windows"``, ``"macos"`` or ``"linux"`` (other POSIX systems report ``"linux"``)."""
    if sys.platform == "win32":
        return WINDOWS
    if sys.platform == "darwin":
        return MACOS
    return LINUX


def is_windows() -> bool:
    return system() == WINDOWS


def is_macos() -> bool:
    return system() == MACOS


def is_linux() -> bool:
    return system() == LINUX


def is_posix() -> bool:
    return not is_windows()


def display_name() -> str:
    return {WINDOWS: "Windows", MACOS: "macOS", LINUX: "Linux"}[system()]


__all__ = [
    "LINUX",
    "MACOS",
    "WINDOWS",
    "display_name",
    "is_linux",
    "is_macos",
    "is_posix",
    "is_windows",
    "system",
]
