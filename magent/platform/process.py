# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Child processes: hidden windows, process groups, killing whole trees, who listens on a port."""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Any

from magent import platform as _plat


def no_window_kwargs() -> dict[str, Any]:
    """Popen kwargs so a console child does not flash a window (Windows); empty elsewhere."""
    if _plat.is_windows():
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def new_group_kwargs(*, hidden: bool = False) -> dict[str, Any]:
    """Popen kwargs that start the child in its own process group, so :func:`kill_tree` can stop it
    and everything it started (npx → node, shell → dev server …).
    """
    if _plat.is_windows():
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        if hidden:
            flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return {"creationflags": flags}
    return {"start_new_session": True}


def kill_tree(pid: int, *, timeout: float = 15) -> bool:
    """Force-stop ``pid`` and its children. Returns False when nothing could be signalled."""
    if pid <= 0:
        return False
    if _plat.is_windows():
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                timeout=timeout,
                **no_window_kwargs(),
            )
            return True
        except (OSError, subprocess.TimeoutExpired):
            return False
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)  # type: ignore[attr-defined]
        return True
    except (ProcessLookupError, PermissionError, OSError, AttributeError):
        pass
    try:
        os.kill(pid, signal.SIGKILL)  # type: ignore[attr-defined]
        return True
    except (ProcessLookupError, PermissionError, OSError, AttributeError):
        return False


def kill_popen_tree(proc: subprocess.Popen, *, timeout: float = 15) -> None:
    """:func:`kill_tree` for a Popen; falls back to ``proc.kill()``."""
    if proc.poll() is not None:
        return
    if not kill_tree(proc.pid, timeout=timeout):
        try:
            proc.kill()
        except OSError:
            pass


def end_with_parent_kwargs() -> dict[str, Any]:
    """Linux: ask the kernel to SIGTERM the child when mAgent dies (even on a crash or closed terminal).

    Windows gets the same effect from a job object (:func:`job_that_ends_with_agent`); macOS has no such
    switch, so mAgent relies on its exit handler there.
    """
    if not _plat.is_linux():
        return {}

    def _set_pdeathsig() -> None:  # runs in the child between fork and exec
        try:
            import ctypes

            libc = ctypes.CDLL("libc.so.6", use_errno=True)
            pr_set_pdeathsig = 1
            libc.prctl(pr_set_pdeathsig, signal.SIGTERM)
        except Exception:
            pass

    return {"preexec_fn": _set_pdeathsig}


def job_that_ends_with_agent(proc: subprocess.Popen) -> Any:
    """Windows: put the process in a job object so it dies even if the terminal is closed.

    The caller keeps the returned handle; closing it ends the process and its children. None elsewhere.
    """
    if not _plat.is_windows():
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

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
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


def _run_text(cmd: list[str], timeout: float = 10) -> str:
    try:
        return subprocess.check_output(
            cmd, text=True, errors="replace", stderr=subprocess.DEVNULL, timeout=timeout,
            **no_window_kwargs(),
        )
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_netstat_listeners(out: str, port: int) -> list[int]:
    """PIDs from Windows ``netstat -ano`` lines in LISTENING state on ``port``."""
    pids: set[int] = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 5 or not parts[0].upper().startswith("TCP") or "LISTEN" not in line.upper():
            continue
        local = parts[1]
        if not local.endswith(f":{port}"):
            continue
        try:
            pids.add(int(parts[-1]))
        except ValueError:
            continue
    return sorted(pids)


def parse_lsof_pids(out: str) -> list[int]:
    """PIDs from ``lsof -t`` output (one number per line)."""
    return sorted({int(x) for x in out.split() if x.isdigit()})


def parse_ss_listeners(out: str) -> list[int]:
    """PIDs from ``ss -ltnpH`` output (``users:(("llama-server",pid=123,fd=3))``)."""
    return sorted({int(m) for m in re.findall(r"pid=(\d+)", out)})


def pids_listening_on(port: int) -> list[int]:
    """PIDs with a TCP socket listening on ``port`` (empty when unknown or nothing listens)."""
    if port <= 0:
        return []
    if _plat.is_windows():
        return parse_netstat_listeners(_run_text(["netstat", "-ano"]), port)
    if shutil.which("lsof"):
        return parse_lsof_pids(_run_text(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"]))
    if shutil.which("ss"):
        return parse_ss_listeners(_run_text(["ss", "-ltnpH", f"sport = :{port}"]))
    return []


def process_basename(pid: int) -> str:
    """Lower-case executable name of ``pid`` (``llama-server.exe`` / ``llama-server``), or ``""``."""
    if pid <= 0:
        return ""
    if _plat.is_windows():
        out = _run_text(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"]).strip()
        if not out or not out.startswith('"'):
            return ""
        return out.split('","', 1)[0].strip('"').lower()
    comm = Path(f"/proc/{pid}/comm")
    try:
        return comm.read_text(encoding="utf-8").strip().lower()
    except OSError:
        pass
    out = _run_text(["ps", "-p", str(pid), "-o", "comm="]).strip()
    return Path(out).name.lower() if out else ""
