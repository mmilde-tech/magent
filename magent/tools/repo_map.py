# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from pathlib import Path

from magent import config
from magent.core.repo_map import build_repo_map_text


def tool_repo_map(
    workspace: Path,
    *,
    query: str | None = None,
    max_files: int | None = None,
    user_text: str = "",
) -> dict:
    if not config.REPO_MAP_ENABLED:
        return {
            "success": False,
            "error": "repo_map disabled (MAGENT_REPO_MAP=0).",
        }
    cap_files = max_files if max_files is not None else config.REPO_MAP_MAX_FILES
    cap_files = max(3, min(int(cap_files), 25))
    text = build_repo_map_text(
        workspace,
        user_text=user_text,
        query=query,
        max_files=cap_files,
        max_chars=config.REPO_MAP_MAX_CHARS,
    )
    return {
        "success": True,
        "map": text,
        "max_files": cap_files,
        "truncated": "truncated" in text.lower() or "char cap" in text,
    }