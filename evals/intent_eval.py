# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""JSON intent fixtures — prompt + expected turn mode (P1-3)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from core.turn_mode import build_turn_mode_report, compute_turn_mode_state, eval_expectation_errors

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "intent"


def load_intent_fixtures(directory: Path | None = None) -> list[dict[str, Any]]:
    root = directory or FIXTURES_DIR
    out: list[dict[str, Any]] = []
    if not root.is_dir():
        return out
    for path in sorted(root.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw.setdefault("_path", str(path.name))
            out.append(raw)
    return out


def _fixture_workspace(
    fixture: dict[str, Any],
    workspace: Path | None,
) -> tuple[Path, Any]:
    """Return workspace path and optional tempfile.TemporaryDirectory (caller must exit context)."""
    if workspace is not None:
        return workspace, None
    kind = fixture.get("workspace")
    if kind == "static_web":
        td = tempfile.TemporaryDirectory()
        ws = Path(td.name)
        (ws / "index.html").write_text("<html></html>", encoding="utf-8")
        return ws, td
    return Path("."), None


def run_intent_fixture(
    fixture: dict[str, Any],
    *,
    workspace: Path | None = None,
) -> list[str]:
    ws, holder = _fixture_workspace(fixture, workspace)
    try:
        return _run_intent_fixture_on_workspace(fixture, ws)
    finally:
        if holder is not None:
            holder.cleanup()


def _run_intent_fixture_on_workspace(
    fixture: dict[str, Any],
    ws: Path,
) -> list[str]:
    prompt = str(fixture.get("prompt") or "")
    ctx = fixture.get("context") or {}
    ask_mode = bool(ctx.get("ask_mode", False))
    vision_bridged = bool(ctx.get("vision_bridged", False))
    file_scope = bool(ctx.get("file_scope_active", False))
    state = compute_turn_mode_state(
        prompt,
        ws.resolve(),
        ask_mode=ask_mode,
        vision_bridged=vision_bridged,
        file_scope_active=file_scope,
    )
    report = build_turn_mode_report(
        prompt,
        state,
        ask_mode=ask_mode,
        file_scope_summary=str(ctx.get("file_scope_summary") or ""),
        workspace=ws.resolve(),
    )
    return eval_expectation_errors(report, fixture.get("expect") or {})