# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Persistent user environment variables."""

from __future__ import annotations

import os

from magent import platform as _plat


def user_env(name: str) -> str:
    """Value of ``name`` from the process env, else (Windows) from the user profile in the registry.

    ``setx`` writes ``HKCU\\Environment`` but processes started before it (or GUI children such as the
    Desktop bridge) do not see the new value. POSIX has no such store: shells export variables from
    their profile, and the process env is the only source.
    """
    value = os.environ.get(name, "").strip()
    if value or not _plat.is_windows():
        return value
    try:
        import winreg  # type: ignore[import-not-found]

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment") as key:
            raw, _ = winreg.QueryValueEx(key, name)
            return str(raw).strip().strip('"')
    except OSError:
        return ""
