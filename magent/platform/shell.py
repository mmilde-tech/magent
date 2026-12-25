# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Which shell runs model commands, how argument strings are split."""

from __future__ import annotations

import os
import shlex
import shutil
from pathlib import Path

from magent import platform as _plat

_POSIX_SHELLS = ("zsh", "bash")


def split_args(text: str) -> list[str]:
    """``shlex.split`` with Windows-friendly rules on Windows (backslashes in paths survive)."""
    return shlex.split(text, posix=_plat.is_posix())


def windows_powershell() -> list[str]:
    """PowerShell 7 (``pwsh``) when installed, else Windows PowerShell 5."""
    pwsh = shutil.which("pwsh")
    if pwsh:
        return [pwsh]
    return [shutil.which("powershell") or "powershell"]


def is_powershell5() -> bool:
    """Windows PowerShell 5.x: no ``&&``; mAgent rewrites model one-liners for it."""
    return _plat.is_windows() and not shutil.which("pwsh")


def posix_shell() -> str:
    """The user's login shell when it is zsh or bash (macOS default: zsh), else bash, else sh."""
    login = os.environ.get("SHELL", "")
    if login and Path(login).name in _POSIX_SHELLS and Path(login).exists():
        return login
    return shutil.which("bash") or shutil.which("sh") or "/bin/sh"


def shell_name() -> str:
    """Human name of the shell model commands run in (shown in the system prompt)."""
    if _plat.is_windows():
        return "PowerShell 7" if shutil.which("pwsh") else "PowerShell"
    name = Path(posix_shell()).name
    return name if name in _POSIX_SHELLS else "sh"


def command_argv(command: str) -> list[str]:
    """argv that runs one command line in :func:`shell_name`'s shell."""
    if _plat.is_windows():
        return [*windows_powershell(), "-NoProfile", "-NonInteractive", "-Command", command]
    # Login shell so Homebrew / nvm / pyenv PATH set in the profile is visible (as in a terminal).
    return [posix_shell(), "-lc", command]
