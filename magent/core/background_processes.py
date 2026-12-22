# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Commands that keep running (dev servers, watchers): start, read their output, stop.

Starting goes through ``run_terminal`` (background=true), so the same permission, Allow/Deny and
block-list checks apply. Nothing here can touch a process that mAgent did not start.
"""

from __future__ import annotations

import atexit
import itertools
import platform
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from magent.core.shell_runtime import _kill_process_tree, sanitized_shell_env, shell_argv

MAX_RUNNING = 4
START_WAIT_SEC = 25
_BUFFER_CHARS = 200_000
_READ_CHARS = 6_000
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "0.0.0.0"}

_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
_URL = re.compile(r"\bhttps?://(localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0):(\d{2,5})\b", re.I)
_PORT = re.compile(r"\bport\b\D{0,5}(\d{4,5})\b", re.I)
_PORT_TAKEN = re.compile(r"\bin use\b|\balready\b|\boccupied\b|EADDRINUSE", re.I)


@dataclass
class BackgroundProcess:
    id: str
    command: str
    workspace: Path
    proc: subprocess.Popen
    keep: bool = False
    url: str = ""
    job: Any = None  # Windows job handle: the process dies with mAgent
    text: str = ""
    unread: int = 0  # characters not returned yet
    lock: threading.Lock = field(default_factory=threading.Lock)

    def running(self) -> bool:
        return self.proc.poll() is None

    def pump(self) -> None:
        """Reader thread: a full pipe would block the process."""
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            clean = _ANSI.sub("", line)
            with self.lock:
                self.text = (self.text + clean)[-_BUFFER_CHARS:]
                self.unread = min(self.unread + len(clean), len(self.text))
        self.proc.stdout.close()

    def take_output(self) -> str:
        with self.lock:
            new = self.text[len(self.text) - self.unread :]
            self.unread = 0
        return new if len(new) <= _READ_CHARS else "…\n" + new[-_READ_CHARS:]

    def find_url(self) -> str:
        """The local address from the output, once it answers."""
        if self.url or not self.running():
            return self.url
        with self.lock:
            text = self.text
        # "Port 5173 is in use" names someone else's server.
        text = "\n".join(line for line in text.splitlines() if not _PORT_TAKEN.search(line))
        ports = [(m.group(0).split("://")[0].lower(), m.group(2)) for m in _URL.finditer(text)]
        ports = ports or [("http", m.group(1)) for m in _PORT.finditer(text)]
        for scheme, port in dict.fromkeys(ports):
            for host in ("localhost", "127.0.0.1"):
                url = f"{scheme}://{host}:{port}/"
                if _answers(url):
                    self.url = url
                    return url
        return ""

    def report(self) -> dict[str, Any]:
        alive = self.running()
        out: dict[str, Any] = {
            "success": True,
            "id": self.id,
            "command": self.command,
            "status": "running" if alive else f"ended (exit code {self.proc.returncode})",
            "output": self.take_output(),
        }
        if alive and self.find_url():
            out["url"] = self.url
        return out


_lock = threading.RLock()
_processes: dict[str, BackgroundProcess] = {}
_ids = itertools.count(1)


def _answers(url: str) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=1.5):
            return True
    except urllib.error.HTTPError:
        return True  # an error page is still a server
    except (OSError, ValueError):
        return False


def _mine(workspace: Path) -> list[BackgroundProcess]:
    root = workspace.resolve()
    with _lock:
        return [p for p in _processes.values() if p.workspace == root]


def start(
    workspace: Path,
    command: str,
    *,
    keep: bool = False,
    wait_sec: float = START_WAIT_SEC,
    should_cancel: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Start the (already approved) command; return once it serves, ends, or the wait is over."""
    same = next((p for p in _mine(workspace) if p.command == command and p.running()), None)
    if same:
        same.keep = same.keep or keep
        return {**same.report(), "note": "This command is already running; it was not started again."}
    with _lock:
        if sum(p.running() for p in _processes.values()) >= MAX_RUNNING:
            return {
                "success": False,
                "error": f"{MAX_RUNNING} background processes are already running. Stop one first.",
            }
        entry = _spawn(workspace, command, keep)
        _processes[entry.id] = entry

    deadline = time.monotonic() + max(1.0, min(float(wait_sec), 120.0))
    while time.monotonic() < deadline and entry.running() and not entry.find_url():
        if should_cancel and should_cancel():
            stop(workspace, entry.id)
            return {"success": False, "error": "Command cancelled.", "cancelled": True}
        time.sleep(0.3)
    if not entry.running():
        time.sleep(0.2)  # let the reader finish
        out = entry.report()
        out["success"] = entry.proc.returncode == 0
        out["note"] = "The command ended by itself, so nothing is running in the background."
        if not out["success"]:
            out["error"] = f"The command stopped with exit code {entry.proc.returncode}. See output."
        with _lock:
            _processes.pop(entry.id, None)
        return out
    out = entry.report()
    out["note"] = (
        "Running. Test a page with verify_runtime(page=url). Read later output or stop it with "
        "background_process."
        + ("" if keep else " It is stopped when this request ends.")
    )
    return out


def _spawn(workspace: Path, command: str, keep: bool) -> BackgroundProcess:
    from magent.core.llama_server import job_that_ends_with_agent

    env = sanitized_shell_env()
    env.update(BROWSER="none", NO_COLOR="1", FORCE_COLOR="0", PYTHONUNBUFFERED="1")
    kw: dict[str, Any] = {}
    if platform.system() == "Windows":
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    else:
        kw["start_new_session"] = True
    proc = subprocess.Popen(
        shell_argv(command),
        cwd=str(workspace.resolve()),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        **kw,
    )
    entry = BackgroundProcess(
        id=f"bg{next(_ids)}",
        command=command,
        workspace=workspace.resolve(),
        proc=proc,
        keep=keep,
        job=job_that_ends_with_agent(proc),
    )
    threading.Thread(target=entry.pump, daemon=True).start()
    return entry


def _end(entry: BackgroundProcess) -> None:
    _kill_process_tree(entry.proc)
    try:
        entry.proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        entry.proc.kill()


def stop(workspace: Path, process_id: str = "") -> dict[str, Any]:
    """Stop one process of this workspace, or all of them."""
    chosen = [p for p in _mine(workspace) if process_id in ("", "all", p.id)]
    if not chosen:
        return {"success": False, "error": _unknown(workspace, process_id)}
    for entry in chosen:
        _end(entry)
        with _lock:
            _processes.pop(entry.id, None)
    return {"success": True, "stopped": [f"{p.id}: {p.command}" for p in chosen]}


def _unknown(workspace: Path, process_id: str) -> str:
    ids = ", ".join(p.id for p in _mine(workspace))
    what = f"No background process {process_id!r}." if process_id else "No background process."
    return what + (f" Running: {ids}." if ids else " Start one with run_terminal(background=true).")


def listing(workspace: Path) -> list[dict[str, Any]]:
    return [
        {
            "id": p.id,
            "command": p.command,
            "status": "running" if p.running() else f"ended (exit code {p.proc.returncode})",
            "url": p.url,
        }
        for p in _mine(workspace)
    ]


def tool_background_process(workspace: Path, action: str = "read", process_id: str = "") -> dict:
    action = (action or "read").strip().lower()
    process_id = (process_id or "").strip()
    if action == "list":
        return {"success": True, "processes": listing(workspace)}
    if action == "stop":
        return stop(workspace, process_id)
    if action != "read":
        return {"success": False, "error": "action must be read, stop, or list."}
    mine = _mine(workspace)
    entry = next((p for p in mine if p.id == process_id), None)
    if entry is None and not process_id and len(mine) == 1:
        entry = mine[0]
    return entry.report() if entry else {"success": False, "error": _unknown(workspace, process_id)}


def end_of_request(workspace: Path) -> list[str]:
    """Stop what was only needed for this request; returns lines for the activity log."""
    notes: list[str] = []
    for entry in _mine(workspace):
        if entry.keep and entry.running():
            where = f" at {entry.url}" if entry.url else ""
            notes.append(f"Still running{where}: {entry.command} (/processes stop ends it)")
            continue
        if entry.running():
            notes.append(f"Stopped background process: {entry.command}")
        stop(workspace, entry.id)
    return notes


def served_url(workspace: Path, url: str) -> str | None:
    """The url when it belongs to a process mAgent started here, else None."""
    try:
        want = urlsplit(url.strip())
        port = want.port
    except ValueError:
        return None
    host = f"[{want.hostname}]" if want.hostname and ":" in want.hostname else want.hostname
    if want.scheme not in ("http", "https") or host not in _LOCAL_HOSTS or want.username:
        return None
    for entry in _mine(workspace):
        if entry.running() and entry.find_url() and urlsplit(entry.url).port == port:
            rest = (want.path or "/") + (f"?{want.query}" if want.query else "")
            return entry.url.rstrip("/") + rest + (f"#{want.fragment}" if want.fragment else "")
    return None


def stop_everything() -> None:
    with _lock:
        entries = list(_processes.values())
        _processes.clear()
    for entry in entries:
        _end(entry)


atexit.register(stop_everything)
