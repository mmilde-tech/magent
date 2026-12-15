# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Fine-grained step events for debugging and UI timeline (Phase 2)."""

from __future__ import annotations

import json
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Callable

import config

_active: ContextVar["StepRecorder | None"] = ContextVar("magent_step_recorder", default=None)


def active_recorder() -> StepRecorder | None:
    return _active.get()

TimelineFn = Callable[[str, str], None]


def _events_path() -> Path:
    d = config.STATE_DIR / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d / "step-events.jsonl"


def _write_event(payload: dict[str, Any]) -> None:
    if not config.STEP_TRACE_ENABLED:
        return
    payload.setdefault("ts", time.time())
    line = json.dumps(payload, ensure_ascii=False, default=str)
    path = _events_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def on_guidance(text: str, *, trigger: str = "") -> None:
    rec = _active.get()
    if rec:
        rec.guidance(text, trigger=trigger)


def on_llm_call(progress: Any) -> None:
    """Log per-call timing and prompt-cache reuse (cache_n vs prompt_n) to step-events.jsonl."""
    rec = _active.get()
    _write_event(
        {
            "event": "llm_call",
            "trace_id": rec.trace_id if rec else None,
            "elapsed_sec": round(float(getattr(progress, "elapsed_sec", 0.0) or 0.0), 2),
            "first_token_sec": getattr(progress, "first_token_sec", None),
            "prompt_tokens": getattr(progress, "prompt_tokens", None),
            "prompt_n": getattr(progress, "prompt_n", None),
            "cache_n": getattr(progress, "cache_n", None),
            "prompt_ms": getattr(progress, "prompt_ms", None),
            "completion_tokens": getattr(progress, "completion_tokens", None),
            "tokens_per_sec": getattr(progress, "tokens_per_sec", None),
            "reasoning_tokens_est": (getattr(progress, "reasoning_chars", 0) or 0) // 4,
            "finish_reason": getattr(progress, "finish_reason", None),
        }
    )


def loop_reflection_message(tool_name: str, streak: int) -> str:
    if tool_name == "restore_file":
        return (
            f"You have called `restore_file` with the same arguments {streak} times. "
            "Stop restoring — read the current file and fix forward with edit_file or "
            "apply_patch unless the user explicitly asked to revert."
        )
    return (
        f"You have called `{tool_name}` with the same arguments {streak} times. "
        "Pause: read the last tool results, change approach (different path/args/tool), "
        "or finish with an honest status."
    )


class StepRecorder:
    def __init__(
        self,
        trace_id: str,
        *,
        workspace: Path | None = None,
        on_timeline: TimelineFn | None = None,
    ) -> None:
        self.trace_id = trace_id
        self.workspace = workspace
        self._on_timeline = on_timeline
        self._token = None

    def __enter__(self) -> StepRecorder:
        self._token = _active.set(self)
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._token is not None:
            _active.reset(self._token)
            self._token = None

    def _emit(self, event: str, **fields: Any) -> None:
        payload: dict[str, Any] = {
            "event": event,
            "trace_id": self.trace_id,
            **fields,
        }
        if self.workspace:
            payload["workspace"] = str(self.workspace.resolve())
        _write_event(payload)
        label = fields.get("label") or fields.get("tool") or event.replace("_", " ")
        if self._on_timeline:
            self._on_timeline(event, str(label)[:120])

    def step_started(self, step: int) -> None:
        self._emit("step_started", step=step, label=f"Step {step}")

    def step_finished(self, step: int, *, tool_count: int = 0) -> None:
        self._emit(
            "step_finished",
            step=step,
            tool_count=tool_count,
            label=f"Step {step} done",
        )

    def tool_invocation(self, tool: str, *, path: str = "", ok: bool | None = None) -> None:
        bits = [tool]
        if path:
            bits.append(path)
        if ok is not None:
            bits.append("ok" if ok else "fail")
        self._emit(
            "tool_invocation",
            tool=tool,
            path=path or None,
            ok=ok,
            label=" · ".join(bits),
        )

    def guidance(self, text: str, *, trigger: str = "") -> None:
        self._emit(
            "guidance_injected",
            text=text[:4000],
            preview=text[:280],
            trigger=trigger or None,
            label="Guidance",
        )

    def gate_blocked(self, gate: str, detail: str = "") -> None:
        self._emit(
            "gate_blocked",
            gate=gate,
            detail=detail[:200],
            label=f"Gate: {gate}",
        )

    def loop_detected(self, tool: str, streak: int) -> None:
        self._emit(
            "loop_detected",
            tool=tool,
            streak=streak,
            label=f"Loop: {tool} ×{streak}",
        )

    def structured_tool_retry(self, *, ok: bool, method: str = "") -> None:
        self._emit(
            "structured_tool_retry",
            ok=ok,
            method=method or None,
            label=f"Structured repair {'ok' if ok else 'failed'}"
            + (f" ({method})" if method and ok else ""),
        )