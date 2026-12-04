# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
"""Per-workspace consent before running the project's native test command."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from core.project_test_runner import detected_test_command

ConsentChoice = Literal["once", "always", "never", "cancel"]


def _settings_path(workspace: Path) -> Path:
    return workspace.resolve() / ".local-agent" / "ui_settings.json"


def _load(workspace: Path) -> dict:
    path = _settings_path(workspace)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save(workspace: Path, data: dict) -> None:
    path = _settings_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _test_consent_block(data: dict) -> dict:
    block = data.get("project_test_consent")
    if not isinstance(block, dict):
        block = {}
        data["project_test_consent"] = block
    return block


def is_test_command_denied(workspace: Path, command: str) -> bool:
    if not command.strip():
        return True
    block = _test_consent_block(_load(workspace))
    never = block.get("never") or []
    return command in never


def is_test_command_always_allowed(workspace: Path, command: str) -> bool:
    if not command.strip():
        return False
    block = _test_consent_block(_load(workspace))
    always = block.get("always") or []
    return command in always


def record_test_consent(
    workspace: Path,
    command: str,
    choice: ConsentChoice,
) -> None:
    if not command.strip() or choice in ("cancel", "once"):
        return
    data = _load(workspace)
    block = _test_consent_block(data)
    key = "always" if choice == "always" else "never"
    lst = list(block.get(key) or [])
    if command not in lst:
        lst.append(command)
    block[key] = lst
    if choice == "always":
        never = [c for c in (block.get("never") or []) if c != command]
        block["never"] = never
    elif choice == "never":
        always = [c for c in (block.get("always") or []) if c != command]
        block["always"] = always
    _save(workspace, data)


def ensure_project_test_consent(
    ui: object,
    workspace: Path,
    *,
    session_allowed: set[str] | None = None,
) -> bool:
    """Return True if the project's test command may run."""
    cmd = detected_test_command(workspace)
    if not cmd:
        return False
    if is_test_command_denied(workspace, cmd):
        return False
    if is_test_command_always_allowed(workspace, cmd):
        return True
    if session_allowed and cmd in session_allowed:
        return True
    prompt = (
        f"Allow mAgent to run the project's tests in this workspace?\n"
        f"{cmd}\n"
        "(y) once · (a) always · (n) never · other = cancel"
    )
    choice: ConsentChoice = "cancel"
    if hasattr(ui, "confirm_project_test_run"):
        choice = ui.confirm_project_test_run(prompt, cmd)  # type: ignore[attr-defined]
    elif hasattr(ui, "confirm_action"):
        if ui.confirm_action(prompt + "\n\nAllow once?"):  # type: ignore[attr-defined]
            choice = "once"
    if choice == "cancel" or choice == "never":
        if choice == "never":
            record_test_consent(workspace, cmd, "never")
        return False
    if choice == "always":
        record_test_consent(workspace, cmd, "always")
    if session_allowed is not None and choice in ("once", "always"):
        session_allowed.add(cmd)
    return True