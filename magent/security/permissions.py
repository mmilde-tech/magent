# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from magent.config import PermissionMode


def can_read(_mode: PermissionMode) -> bool:
    return True


def can_write(mode: PermissionMode) -> bool:
    return mode in (PermissionMode.EDIT, PermissionMode.FULL, PermissionMode.AUTONOMOUS)


def can_run_shell(mode: PermissionMode) -> bool:
    return mode in (PermissionMode.FULL, PermissionMode.AUTONOMOUS)


def mode_label(mode: PermissionMode) -> str:
    return {
        PermissionMode.READ_ONLY: "READ ONLY",
        PermissionMode.EDIT: "EDIT MODE",
        PermissionMode.FULL: "FULL ACCESS",
        PermissionMode.AUTONOMOUS: "AUTONOMOUS",
    }[mode]
