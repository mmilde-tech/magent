# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from config import PermissionMode

FULL_RESUME_NOTICE = (
    "Resumed session had FULL access — use /permissions edit if that was not intended."
)


def full_resume_notice(*, resumed: bool, permission: PermissionMode) -> str | None:
    if resumed and permission in (PermissionMode.FULL, PermissionMode.AUTONOMOUS):
        return FULL_RESUME_NOTICE
    return None