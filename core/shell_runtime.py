# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import os
import platform
import re
import shutil
import signal
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

SHELL_ENV_BLOCKLIST = frozenset(
    {
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_ACCESS_KEY_ID",
        "MAGENT_LM_STUDIO_API_KEY",
        "GITHUB_PAT",
        "GITHUB_TOKEN",
        "GITLAB_TOKEN",
        "STRIPE_SECRET_KEY",
        "STRIPE_KEY",
        "DATABASE_URL",
        "REDIS_URL",
        "MONGODB_URI",
        "SUPABASE_SERVICE_ROLE_KEY",
    }
)

_SENSITIVE_NAME = re.compile(
    r"(API[_-]?KEY|SECRET|PASSWORD|TOKEN|PRIVATE[_-]?KEY|CREDENTIAL|AUTH)",
    re.I,
)


def shell_name() -> str:
    if platform.system() == "Windows":
        if shutil.which("pwsh"):
            return "PowerShell 7"
        return "PowerShell"
    return "bash"


def _windows_shell_exe() -> list[str]:
    pwsh = shutil.which("pwsh")
    if pwsh:
        return [pwsh]
    ps = shutil.which("powershell") or "powershell"
    return [ps]


def _rewrite_powershell_and_outside_quotes(cmd: str) -> str:
    """Replace && with ; only outside '...' and \"...\" (R2-1: avoid breaking string literals)."""
    if "&&" not in cmd:
        return cmd
    out: list[str] = []
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if ch in "'\"":
            quote = ch
            j = i + 1
            while j < n:
                if cmd[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if cmd[j] == quote:
                    j += 1
                    break
                j += 1
            out.append(cmd[i:j])
            i = j
            continue
        j = i
        while j < n and cmd[j] not in "'\"":
            j += 1
        segment = re.sub(r"\s+&&\s+", "; ", cmd[i:j])
        out.append(segment)
        i = j
    return "".join(out)


def prepare_shell_command(command: str) -> tuple[str, list[str]]:
    """Normalize model-generated one-liners; return (command, notes for tool result)."""
    cmd = command.strip()
    notes: list[str] = []
    if platform.system() != "Windows":
        return cmd, notes
    if shutil.which("pwsh"):
        return cmd, notes
  # Windows PowerShell 5.x — no &&, limited Unix tools.
    rewritten = _rewrite_powershell_and_outside_quotes(cmd)
    if rewritten != cmd:
        cmd = rewritten
        notes.append("Rewrote '&&' to ';' for Windows PowerShell.")
    if re.search(r"(?:^|[\s;|&])(grep|sed|awk)(?:\s|$)", cmd, re.I):
        notes.append(
            "Unix grep/sed/awk may be unavailable — use search_in_files or Select-String."
        )
    return cmd, notes


def shell_argv(command: str) -> list[str]:
    cmd, _ = prepare_shell_command(command)
    if platform.system() == "Windows":
        exe = _windows_shell_exe()
        return [*exe, "-NoProfile", "-NonInteractive", "-Command", cmd]
    shell = shutil.which("bash") or shutil.which("sh") or "/bin/sh"
    return [shell, "-lc", cmd]


def sanitized_shell_env() -> dict[str, str]:
    env = dict(os.environ)
    for key in list(env):
        upper = key.upper()
        if upper in SHELL_ENV_BLOCKLIST or _SENSITIVE_NAME.search(key):
            env.pop(key, None)
    return env


def _kill_process_tree(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    pid = proc.pid
    try:
        if platform.system() == "Windows":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                timeout=15,
            )
        else:
            try:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                proc.kill()
    except OSError:
        try:
            proc.kill()
        except OSError:
            pass


@dataclass
class ShellResult:
    returncode: int
    stdout: str
    stderr: str


class ShellCancelled(Exception):
    """Shell run interrupted by user cancel."""


def run_shell_command(
    workspace: Path,
    command: str,
    *,
    timeout_sec: int,
    should_cancel: Callable[[], bool] | None = None,
) -> subprocess.CompletedProcess[str]:
    popen_kw: dict = {
        "cwd": str(workspace.resolve()),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "stdin": subprocess.DEVNULL,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "env": sanitized_shell_env(),
    }
    if platform.system() == "Windows":
        popen_kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kw["start_new_session"] = True

    proc = subprocess.Popen(shell_argv(command), **popen_kw)
    deadline = time.monotonic() + max(1, timeout_sec)
    stdout = ""
    stderr = ""
    try:
        while True:
            if should_cancel and should_cancel():
                _kill_process_tree(proc)
                proc.wait(timeout=5)
                raise ShellCancelled()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _kill_process_tree(proc)
                proc.wait(timeout=5)
                raise subprocess.TimeoutExpired(proc.args, timeout_sec)
            try:
                stdout, stderr = proc.communicate(timeout=min(1.0, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
    except ShellCancelled:
        raise
    return subprocess.CompletedProcess(
        args=proc.args,
        returncode=proc.returncode or 0,
        stdout=stdout or "",
        stderr=stderr or "",
    )