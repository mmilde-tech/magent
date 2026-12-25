# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Auto-inject ranked repo map into the user turn (Aider-style context)."""

from __future__ import annotations

from pathlib import Path

from magent import config
from magent.tools.repo_map import tool_repo_map

_TAG = "[mAgent repo_map]"


def repo_map_turn_suffix(workspace: Path, user_text: str, *, ask_mode: bool) -> str:
    if ask_mode or not config.REPO_MAP_ENABLED or not config.REPO_MAP_AUTO_INJECT:
        return ""
    if _TAG in user_text:
        return ""
    # Any request may need code ("the color does not animate"), but a greeting does not.
    if len(user_text.split()) < 3:
        return ""
    r = tool_repo_map(workspace, user_text=user_text)
    if not r.get("success"):
        return ""
    body = str(r.get("map", "")).strip()
    if not body:
        return ""
    return f"\n\n---\n{_TAG}\n{body}"