# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Per-turn trace JSONL (P3) — one line per turn start/end."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from magent import config
from magent.config import STATE_DIR
from magent.core.agent_log import _logs_dir


def _trace_path() -> Path:
    return _logs_dir() / "turn-trace.jsonl"


def new_turn_trace_id() -> str:
    return uuid4().hex[:12]


def _write(payload: dict[str, Any]) -> None:
    if not config.TURN_TRACE_ENABLED:
        return
    payload.setdefault("ts", time.time())
    line = json.dumps(payload, ensure_ascii=False, default=str)
    path = _trace_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def log_turn_begin(
    trace_id: str,
    *,
    user_preview: str,
    primary_mode: str,
    workspace: Path,
    model_id: str,
) -> float:
    t0 = time.time()
    _write(
        {
            "event": "turn_begin",
            "trace_id": trace_id,
            "workspace": str(workspace.resolve()),
            "model_id": model_id,
            "primary_mode": primary_mode,
            "user_preview": user_preview[:240],
            "state_dir": str(STATE_DIR),
        }
    )
    return t0


def log_turn_end(
    trace_id: str,
    *,
    t0: float,
    success: bool,
    iterations: int,
    tools: list[str],
    trust: dict[str, str],
    error: str | None = None,
) -> None:
    _write(
        {
            "event": "turn_end",
            "trace_id": trace_id,
            "duration_sec": round(time.time() - t0, 3),
            "success": success,
            "iterations": iterations,
            "tools": tools[:40],
            "trust": trust,
            "error": (error or "")[:400] or None,
        }
    )