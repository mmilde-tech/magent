# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

from magent.config import PermissionMode
from magent.core.shell_runtime import (
    ShellCancelled,
    prepare_shell_command,
    run_shell_command,
    shell_name,
)
from magent.security.permissions import can_run_shell
from magent.security.shell_exfil import shell_exfil_blocked

BLOCKED_PATTERNS = [
    re.compile(r"(?:^|[;&|]\s*)format(?:\s|$)", re.I),
    re.compile(r"diskpart", re.I),
    re.compile(r"remove-item\s+[a-z]:\\", re.I),
    re.compile(r"\brmdir\s+/s\s+[a-z]:\\", re.I),
    re.compile(r"reg\s+delete", re.I),
    re.compile(r"shutdown\s+/[rs]", re.I),
    re.compile(r"\bsudo\s+", re.I),
    re.compile(r"\brm\s+-rf\s+/", re.I),
    # Recursive rm in any flag spelling (-fr, -r -f, --recursive --force) aimed at / or ~
    re.compile(
        r"\brm\b[^;&|]*\s--?(?:\w*[rf]\w*|recursive|force)\b[^;&|]*\s['\"]?(?:/|~)/?\*?['\"]?(?:\s|$)",
        re.I,
    ),
    # Remove-Item with options before a bare drive root (Remove-Item -Recurse -Force C:\)
    re.compile(r"\bremove-item\b[^;&|]*\s['\"]?[a-z]:[\\/]?\*?['\"]?(?:\s|$)", re.I),
    re.compile(r"\bmkfs\b", re.I),
    re.compile(r"\bdd\s+if=", re.I),
    # POSIX / macOS equivalents
    re.compile(r"\bdoas\s+", re.I),
    re.compile(r"\bdiskutil\s+(?:erase\w*|partition\w*|zero\w*|secureerase|reformat|apfs\s+delete\w*)\b", re.I),
    re.compile(r"\bcsrutil\b|\bspctl\s+--master-disable\b|\bnvram\b", re.I),
    re.compile(r"(?:^|[;&|]\s*)(?:reboot|halt|poweroff)(?:\s|$)|\bshutdown\s+(?:-[hrpP]\b|now\b)", re.I),
    re.compile(r"\bchmod\s+-R\s+0?777\s+['\"]?(?:/|~)/?['\"]?(?:\s|$)", re.I),
    re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:"),  # fork bomb
]

MAX_OUTPUT = 24_000
DEFAULT_TIMEOUT = 120


def shell_command_blocked(command: str) -> str | None:
    """Same block list for run_terminal and verify.yaml hooks."""
    for pat in BLOCKED_PATTERNS:
        if pat.search(command):
            return f"Command blocked by safety policy: {pat.pattern}"
    return None


def cap_output(text: str, limit: int = MAX_OUTPUT) -> str:
    """Keep the start and, mostly, the end: errors and test summaries print last."""
    if len(text) <= limit:
        return text
    head = limit // 4
    tail = limit - head
    omitted = len(text) - head - tail
    return f"{text[:head]}\n… [{omitted} chars omitted] …\n{text[-tail:]}"


def tool_run_terminal(
    workspace: Path,
    command: str,
    permission: PermissionMode,
    timeout_sec: int = DEFAULT_TIMEOUT,
    *,
    should_cancel: Callable[[], bool] | None = None,
    background: bool = False,
    keep_running: bool = False,
) -> dict:
    if not can_run_shell(permission):
        return {
            "success": False,
            "error": "Shell execution requires FULL ACCESS permission (/permissions).",
        }
    command = command.strip()
    if not command:
        return {"success": False, "error": "Empty command."}
    reason = shell_command_blocked(command)
    if reason:
        return {"success": False, "error": reason}
    exfil = shell_exfil_blocked(command)
    if exfil:
        return {"success": False, "error": exfil}
    if background:
        from magent.core.background_processes import start

        try:
            return start(
                workspace, command, keep=keep_running, should_cancel=should_cancel
            )
        except OSError as e:
            return {"success": False, "error": str(e), "command": command}
    command, prep_notes = prepare_shell_command(command)
    try:
        completed = run_shell_command(
            workspace,
            command,
            timeout_sec=max(5, min(timeout_sec, 600)),
            should_cancel=should_cancel,
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": f"Command timed out after {timeout_sec}s",
            "command": command,
            "hint": "A server or watcher never ends: start it with background=true.",
        }
    except ShellCancelled:
        return {
            "success": False,
            "error": "Command cancelled.",
            "command": command,
            "cancelled": True,
        }
    except OSError as e:
        return {"success": False, "error": str(e), "command": command}

    stdout = cap_output(completed.stdout or "")
    stderr = cap_output(completed.stderr or "")
    ok = completed.returncode == 0
    payload: dict = {
        "success": ok,
        "exit_code": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "command": command,
        "shell": shell_name(),
        "truncated": len(completed.stdout or "") > MAX_OUTPUT
        or len(completed.stderr or "") > MAX_OUTPUT,
    }
    if prep_notes:
        payload["shell_notes"] = prep_notes
    if not ok:
        hint = _shell_failure_hint(stderr, prep_notes)
        if hint:
            payload["hint"] = hint
    return payload


def _shell_failure_hint(stderr: str, prep_notes: list[str]) -> str:
    err = (stderr or "").lower()
    if "&&" in err and "not a valid statement separator" in err:
        return (
            "Command was blocked by PowerShell syntax (&&). "
            "Use ';' between commands or search_in_files instead of grep."
        )
    if "grep" in err and ("not recognized" in err or "not found" in err):
        return "grep is not on PATH — use search_in_files or Select-String in PowerShell."
    if prep_notes:
        return prep_notes[0]
    return (
        "Shell ran after you allowed it — this is a command error (exit≠0), not a denied popup."
    )