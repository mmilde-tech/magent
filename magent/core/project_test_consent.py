# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Test-run consent stored in mAgent STATE_DIR (not inside the workspace)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from magent import config
from magent.core.project_test_runner import detected_test_command, test_run_consent_signature

ConsentChoice = Literal["once", "always", "never", "cancel"]

_CONSENT_FILE = config.STATE_DIR / "project_test_consent.json"


def _load_all() -> dict:
    if not _CONSENT_FILE.is_file():
        return {}
    try:
        raw = json.loads(_CONSENT_FILE.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_all(data: dict) -> None:
    _CONSENT_FILE.parent.mkdir(parents=True, exist_ok=True)
    _CONSENT_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _workspace_key(workspace: Path) -> str:
    return str(workspace.resolve())


def _entry(data: dict, workspace: Path) -> dict | None:
    block = data.get("workspaces")
    if not isinstance(block, dict):
        return None
    row = block.get(_workspace_key(workspace))
    return row if isinstance(row, dict) else None


def _signature_matches(row: dict, workspace: Path) -> bool:
    want = test_run_consent_signature(workspace)
    return row.get("signature") == want


def is_test_command_denied(workspace: Path, command: str) -> bool:
    if not command.strip():
        return True
    row = _entry(_load_all(), workspace)
    if not row:
        return False
    return row.get("choice") == "never" and _signature_matches(row, workspace)


def is_test_command_always_allowed(workspace: Path, command: str) -> bool:
    if not command.strip():
        return False
    row = _entry(_load_all(), workspace)
    if not row:
        return False
    return row.get("choice") == "always" and _signature_matches(row, workspace)


def record_test_consent(
    workspace: Path,
    command: str,
    choice: ConsentChoice,
) -> None:
    if not command.strip() or choice in ("cancel", "once"):
        return
    data = _load_all()
    block = data.setdefault("workspaces", {})
    row = {
        "choice": choice,
        "command": command,
        "signature": test_run_consent_signature(workspace),
    }
    block[_workspace_key(workspace)] = row
    _save_all(data)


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
        "(y) this session · (a) always · (n) never · other = cancel"
    )
    choice: ConsentChoice = "cancel"
    if hasattr(ui, "confirm_project_test_run"):
        choice = ui.confirm_project_test_run(prompt, cmd)  # type: ignore[attr-defined]
    elif hasattr(ui, "confirm_action"):
        if ui.confirm_action(prompt + "\n\nAllow this session?"):  # type: ignore[attr-defined]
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