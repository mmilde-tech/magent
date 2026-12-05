# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Pin latest read_file/read_block tool payloads during context trim."""

from __future__ import annotations

import json
from typing import Any

import config


def tool_result_path(tool_name: str, result: dict[str, Any]) -> str | None:
    if not result.get("success"):
        return None
    if tool_name not in ("read_file", "read_block"):
        return None
    p = result.get("path")
    return str(p).replace("\\", "/").lower() if isinstance(p, str) and p.strip() else None


def invalidate_pin_for_path(
    pins_by_path: dict[str, str],
    preserve_ids: set[str],
    *,
    path: str,
) -> None:
    """Drop a pinned read after the file was edited (full read text no longer matches disk)."""
    if not config.CONTEXT_PIN_READS_ENABLED:
        return
    key = path.replace("\\", "/").lower()
    old_id = pins_by_path.pop(key, None)
    if old_id:
        preserve_ids.discard(old_id)


def register_pin(
    pins_by_path: dict[str, str],
    preserve_ids: set[str],
    *,
    path: str,
    tool_call_id: str,
) -> None:
    if not config.CONTEXT_PIN_READS_ENABLED:
        return
    key = path.replace("\\", "/").lower()
    old = pins_by_path.get(key)
    if old and old != tool_call_id:
        preserve_ids.discard(old)
    pins_by_path[key] = tool_call_id
    preserve_ids.add(tool_call_id)


def re_read_stub(result: dict[str, Any]) -> str:
    sl = result.get("start_line")
    el = result.get("end_line")
    path = str(result.get("path", "") or "")
    if isinstance(sl, int) and isinstance(el, int):
        return json.dumps(
            {
                "stub": True,
                "path": path,
                "start_line": sl,
                "end_line": el,
                "note": f"Pinned read truncated — re-read {path} lines {sl}–{el} "
                "with read_file(line_numbers true) or read_block.",
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "stub": True,
            "path": path,
            "note": f"Pinned read truncated — call read_block or read_file on {path}.",
        },
        ensure_ascii=False,
    )


def parse_tool_payload(text: str) -> dict[str, Any] | None:
    try:
        row = json.loads(text)
    except json.JSONDecodeError:
        return None
    return row if isinstance(row, dict) else None