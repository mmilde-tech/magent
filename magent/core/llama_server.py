# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Start llama.cpp `llama-server` in the background so mAgent needs only one terminal."""

from __future__ import annotations

import atexit
import os
import shlex
import subprocess
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import urlparse

from magent import config

LOG_PATH = config.AGENT_STATE_DIR / "llama-server.log"
VISION_LOG_PATH = config.AGENT_STATE_DIR / "llama-vision-server.log"

_proc: subprocess.Popen | None = None
_vision_proc: subprocess.Popen | None = None
_job_handle = None
_vision_job_handle = None
_vision_users = 0
_vision_lock = threading.Lock()
_atexit_registered = False
_runtime_coder_model: str = ""


def coder_model_path() -> Path:
    """Active coder GGUF (menu switch overrides MAGENT_LLAMA_MODEL for this process)."""
    if _runtime_coder_model:
        return Path(_runtime_coder_model)
    from magent.core.coder_model_catalog import load_persisted_active_path

    persisted = load_persisted_active_path()
    if persisted is not None:
        return persisted
    return Path(config.LLAMA_MODEL_PATH)


def set_active_coder_model(path: Path) -> None:
    global _runtime_coder_model
    _runtime_coder_model = str(path.resolve())


def switch_coder_model(path: Path, status_cb: Callable[[str], None] | None = None) -> str | None:
    """Stop llama-server and start it with another local GGUF."""
    path = path.resolve()
    if not path.is_file():
        return f"Model file not found: {path}"
    from magent.core.coder_model_catalog import persist_active_path

    if path == coder_model_path() and _coder_ready():
        return None
    set_active_coder_model(path)
    persist_active_path(path)
    stop()
    return ensure_running(status_cb)


def _health_status(host: str | None = None) -> int | None:
    """HTTP status of /health (200 ready, 503 loading), or None when nothing listens."""
    base = (host or config.LM_STUDIO_HOST).rstrip("/")
    try:
        with urllib.request.urlopen(f"{base}/health", timeout=2) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return None


def log_tail(lines: int = 12, *, vision: bool = False) -> str:
    path = VISION_LOG_PATH if vision else LOG_PATH
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.strip().splitlines()[-lines:])


def _kill_with_parent(proc: subprocess.Popen, *, vision: bool = False) -> None:
    global _job_handle, _vision_job_handle
    if job := job_that_ends_with_agent(proc):
        if vision:
            _vision_job_handle = job
        else:
            _job_handle = job


def job_that_ends_with_agent(proc: subprocess.Popen) -> Any:
    """Windows: put the process in a job object so it dies even if the terminal is closed.

    The caller keeps the returned handle; closing it ends the process and its children.
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class BasicLimits(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IoCounters(ctypes.Structure):
            _fields_ = [
                (name, ctypes.c_uint64)
                for name in (
                    "ReadOperationCount",
                    "WriteOperationCount",
                    "OtherOperationCount",
                    "ReadTransferCount",
                    "WriteTransferCount",
                    "OtherTransferCount",
                )
            ]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimits),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        kernel32.SetInformationJobObject.argtypes = (
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        )
        kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = ExtendedLimits()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        job_object_extended_limit_information = 9
        kernel32.SetInformationJobObject(
            job, job_object_extended_limit_information, ctypes.byref(info), ctypes.sizeof(info)
        )
        kernel32.AssignProcessToJobObject(job, int(proc._handle))  # type: ignore[attr-defined]
        return job
    except Exception:
        return None


def _terminate(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def stop_vision() -> None:
    global _vision_proc
    _terminate(_vision_proc)
    _vision_proc = None


def stop() -> None:
    global _proc
    _terminate(_proc)
    _proc = None


def stop_all() -> None:
    stop_vision()
    stop()


def _port_from_host(host: str | None) -> int | None:
    if not host or not str(host).strip():
        return None
    raw = str(host).strip()
    if "://" not in raw:
        raw = f"http://{raw}"
    parsed = urlparse(raw)
    if parsed.port:
        return parsed.port
    if parsed.scheme in ("https", "wss"):
        return 443
    return 80


def _win_pids_listening_tcp(local_port: int) -> list[int]:
    if os.name != "nt" or local_port <= 0:
        return []
    pids: set[int] = set()
    try:
        out = subprocess.check_output(
            ["netstat", "-ano"],
            text=True,
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        return []
    token = f":{local_port}"
    for line in out.splitlines():
        if "LISTENING" not in line.upper() or token not in line:
            continue
        parts = line.split()
        if not parts:
            continue
        try:
            pids.add(int(parts[-1]))
        except ValueError:
            continue
    return sorted(pids)


def _win_process_basename(pid: int) -> str:
    if os.name != "nt" or pid <= 0:
        return ""
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            text=True,
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
    except Exception:
        return ""
    if not out or out.lower().startswith("info:"):
        return ""
    return out.split()[0].lower()


def _taskkill_tree(pid: int) -> None:
    if pid <= 0:
        return
    subprocess.run(
        ["taskkill", "/F", "/T", "/PID", str(pid)],
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _stop_llama_listeners_on_configured_hosts() -> None:
    """Stop llama-server.exe bound to mAgent coder/vision ports (quit / desktop exit)."""
    if not config.LLAMA_SERVER_ENABLED or not config.LLAMA_STOP_ON_QUIT:
        return
    hosts: list[str] = [config.LM_STUDIO_HOST]
    if config.VISION_LLAMA_ENABLED:
        vh = (config.VISION_LM_HOST or "").strip()
        if vh:
            hosts.append(vh)
    seen: set[int] = set()
    for host in hosts:
        port = _port_from_host(host)
        if not port:
            continue
        for pid in _win_pids_listening_tcp(port):
            if pid in seen:
                continue
            base = _win_process_basename(pid)
            if base and "llama-server" not in base:
                continue
            seen.add(pid)
            _taskkill_tree(pid)


def shutdown_on_agent_exit() -> None:
    """Stop mAgent-managed llama children, then listeners on :8080 / :8081 when configured."""
    stop_all()
    _stop_llama_listeners_on_configured_hosts()


def _register_atexit() -> None:
    global _atexit_registered
    if _atexit_registered:
        return
    # Desktop bridge is a short-lived helper; Electron runs shutdown on app quit.
    if os.environ.get("MAGENT_DESKTOP_BRIDGE"):
        return
    atexit.register(shutdown_on_agent_exit)
    _atexit_registered = True


def _spawn_server(cmd: list[str], log_path: Path, *, vision: bool) -> subprocess.Popen:
    global _proc, _vision_proc
    config.AGENT_STATE_DIR.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log:
        proc = subprocess.Popen(
            cmd,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            cwd=str(Path(cmd[0]).parent),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    _kill_with_parent(proc, vision=vision)
    if vision:
        _vision_proc = proc
    else:
        _proc = proc
    _register_atexit()
    return proc


def _coder_ready() -> bool:
    return _health_status(config.LM_STUDIO_HOST) == 200


def _vision_ready() -> bool:
    if not config.VISION_LLAMA_ENABLED:
        return True
    return _health_status(config.VISION_LM_HOST) == 200


def ensure_running(
    status_cb: Callable[[str], None] | None = None,
    *,
    should_cancel: Callable[[], bool] | None = None,
) -> str | None:
    """Start the coding llama-server when configured; returns an error text or None."""
    global _proc
    if not config.LLAMA_SERVER_ENABLED or _coder_ready():
        return None

    exe = Path(config.LLAMA_SERVER_EXE)
    model = coder_model_path()
    if not exe.is_file():
        return f"llama-server not found: {exe} (check MAGENT_LLAMA_SERVER)."
    if not model.is_file():
        return f"Model file not found: {model} (check MAGENT_LLAMA_MODEL or coder_models.json)."

    say = status_cb or (lambda msg: print(f"[mAgent] {msg}", flush=True))
    if _health_status(config.LM_STUDIO_HOST) is None:
        say(f"Starting llama-server with {model.name} …")
        _spawn_server(
            [
                str(exe),
                "-m",
                str(model),
                "--alias",
                model.stem.lower(),
                *_host_port_args(config.LM_STUDIO_HOST, 8080),
                *shlex.split(config.LLAMA_SERVER_ARGS, posix=os.name != "nt"),
            ],
            LOG_PATH,
            vision=False,
        )

    say("Loading model (first start can take a minute) …")
    deadline = time.monotonic() + config.LLAMA_START_TIMEOUT_SEC
    while time.monotonic() < deadline:
        if should_cancel and should_cancel():
            return "Cancelled"
        if _coder_ready():
            say("Coder model ready.")
            return None
        if _proc is not None and _proc.poll() is not None:
            tail = log_tail()
            _proc = None
            return f"llama-server stopped while loading. Last log lines ({LOG_PATH}):\n{tail}"
        time.sleep(1)

    stop()
    return (
        f"llama-server did not become ready within {config.LLAMA_START_TIMEOUT_SEC}s. "
        f"Coder log: {LOG_PATH}."
    )


# Startup entry point for the CLI and Desktop. The vision model is not part of it: it loads in
# vision_server() when an image needs it, so it never takes graphics memory from the coder.
ensure_all_running = ensure_running


def recover_all_running(
    status_cb: Callable[[str], None] | None = None,
    *,
    force: bool = False,
    should_cancel: Callable[[], bool] | None = None,
) -> str | None:
    """Restart or start llama-server mid-session after a crash (also used by ``/server``)."""
    global _proc
    if not config.LLAMA_SERVER_ENABLED:
        return (
            f"{config.MODEL_SERVER_NAME} auto-start is off — start it manually "
            f"({config.LM_STUDIO_HOST}) or set MAGENT_LLAMA_SERVER."
        )
    if force:
        stop_all()
        return ensure_running(status_cb, should_cancel=should_cancel)

    if should_cancel and should_cancel():
        return "Cancelled"

    coder_health = _health_status(config.LM_STUDIO_HOST)
    if coder_health == 200:
        return None
    if _proc is not None and _proc.poll() is not None:
        _proc = None
    if _proc is not None and coder_health != 503:
        stop()
    return ensure_running(status_cb, should_cancel=should_cancel)


def _host_port_args(host: str, default_port: int) -> list[str]:
    url = urlparse(host)
    return ["--host", url.hostname or "127.0.0.1", "--port", str(url.port or default_port)]


def _start_vision(say: Callable[[str], None]) -> str | None:
    """Load the vision model. A failure here never touches the coder server."""
    global _vision_proc
    if _vision_ready():
        return None
    exe = Path(config.LLAMA_SERVER_EXE)
    model = Path(config.VISION_LLAMA_MODEL_PATH)
    mmproj = Path(config.VISION_LLAMA_MMPROJ)
    if not exe.is_file():
        return f"llama-server not found: {exe} (check MAGENT_LLAMA_SERVER)."
    if not model.is_file():
        return f"Vision model not found: {model} (check MAGENT_VISION_LLAMA_MODEL)."
    if not mmproj.is_file():
        return f"Vision mmproj not found: {mmproj} (check MAGENT_VISION_MMPROJ)."

    if _health_status(config.VISION_LM_HOST) is None:
        say(f"Loading vision model {model.name} for the attached image…")
        _spawn_server(
            [
                str(exe),
                "-m",
                str(model),
                "--mmproj",
                str(mmproj),
                "--alias",
                config.VISION_MODEL_ID or model.stem.lower(),
                *_host_port_args(config.VISION_LM_HOST, 8081),
                *shlex.split(config.VISION_LLAMA_ARGS, posix=os.name != "nt"),
            ],
            VISION_LOG_PATH,
            vision=True,
        )
    deadline = time.monotonic() + config.VISION_LLAMA_START_TIMEOUT_SEC
    while time.monotonic() < deadline:
        if _vision_ready():
            return None
        if _vision_proc is not None and _vision_proc.poll() is not None:
            _vision_proc = None
            return (
                f"Vision llama-server stopped while loading. Last log lines ({VISION_LOG_PATH}):\n"
                f"{log_tail(vision=True)}"
            )
        time.sleep(1)
    return (
        f"Vision model did not become ready within {config.VISION_LLAMA_START_TIMEOUT_SEC}s. "
        f"Log: {VISION_LOG_PATH}."
    )


@contextmanager
def vision_server(status_cb: Callable[[str], None] | None = None) -> Iterator[str | None]:
    """Keep the vision model loaded only inside this block; yields an error text or None.

    A server mAgent did not start (external host, or another mAgent window) is used but left
    running. Nested or parallel blocks share one server; the last one out unloads it.
    """
    global _vision_users
    if not config.VISION_LLAMA_ENABLED:
        yield None
        return
    say = status_cb or (lambda _msg: None)
    with _vision_lock:
        _vision_users += 1
    try:
        with _vision_lock:
            err = _start_vision(say)
        yield err
    finally:
        with _vision_lock:
            _vision_users -= 1
            if _vision_users == 0 and _vision_proc is not None:
                stop_vision()
                say("Vision model unloaded — memory is free for the coder again.")
