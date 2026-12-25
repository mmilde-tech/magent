# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""What the machine has: OS, CPU architecture, RAM, GPUs (for setup, model choice and /doctor).

Best effort and fast (< 1 s): a probe that fails returns less information, never raises.
"""

from __future__ import annotations

import os
import platform as _stdlib_platform
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from magent import platform as _plat
from magent.platform.process import no_window_kwargs


@dataclass(frozen=True)
class Gpu:
    name: str
    vram_mib: int
    vendor: str  # "nvidia" | "apple" | "amd" | "intel" | "unknown"


@dataclass(frozen=True)
class Hardware:
    os: str  # magent.platform.system()
    arch: str  # "x64" | "arm64" | other machine string
    cpu_cores: int
    ram_mib: int
    gpus: tuple[Gpu, ...] = field(default_factory=tuple)

    @property
    def unified_memory(self) -> bool:
        """Apple Silicon: the GPU uses system RAM."""
        return any(g.vendor == "apple" for g in self.gpus)

    @property
    def nvidia(self) -> bool:
        return any(g.vendor == "nvidia" for g in self.gpus)

    @property
    def vram_mib(self) -> int:
        """Largest dedicated GPU memory (0 when none or unknown)."""
        dedicated = [g.vram_mib for g in self.gpus if g.vendor != "apple"]
        return max(dedicated, default=0)

    @property
    def ram_gib(self) -> float:
        return self.ram_mib / 1024

    def summary(self) -> str:
        gpu = ", ".join(f"{g.name} ({g.vram_mib // 1024} GB)" if g.vram_mib else g.name for g in self.gpus)
        return (
            f"{_plat.display_name()} {self.arch}, {self.cpu_cores} CPU threads, "
            f"{self.ram_gib:.0f} GB RAM" + (f", GPU: {gpu}" if gpu else ", no GPU detected")
        )


def _arch() -> str:
    m = _stdlib_platform.machine().lower()
    if m in ("amd64", "x86_64", "x64"):
        return "x64"
    if m in ("arm64", "aarch64"):
        return "arm64"
    return m or "unknown"


def _run(cmd: list[str], timeout: float = 5) -> str:
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, **no_window_kwargs()
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _ram_mib() -> int:
    if _plat.is_windows():
        try:
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MemoryStatus()
            stat.dwLength = ctypes.sizeof(MemoryStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                return int(stat.ullTotalPhys // (1024 * 1024))
        except Exception:
            return 0
        return 0
    if _plat.is_macos():
        out = _run(["sysctl", "-n", "hw.memsize"]).strip()
        return int(out) // (1024 * 1024) if out.isdigit() else 0
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def parse_nvidia_smi(out: str) -> list[Gpu]:
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[1].isdigit():
            gpus.append(Gpu(name=parts[0], vram_mib=int(parts[1]), vendor="nvidia"))
    return gpus


def _gpus(ram_mib: int, arch: str) -> list[Gpu]:
    gpus: list[Gpu] = []
    if shutil.which("nvidia-smi"):
        gpus.extend(
            parse_nvidia_smi(
                _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
            )
        )
    if _plat.is_macos() and arch == "arm64":
        # Metal can use roughly two thirds of unified memory by default.
        gpus.append(Gpu(name="Apple GPU (Metal)", vram_mib=int(ram_mib * 2 / 3), vendor="apple"))
    if _plat.is_linux() and not gpus and shutil.which("rocm-smi"):
        gpus.append(Gpu(name="AMD GPU (ROCm)", vram_mib=0, vendor="amd"))
    return gpus


def probe() -> Hardware:
    ram = _ram_mib()
    arch = _arch()
    return Hardware(
        os=_plat.system(),
        arch=arch,
        cpu_cores=os.cpu_count() or 1,
        ram_mib=ram,
        gpus=tuple(_gpus(ram, arch)),
    )


def has_vulkan_loader() -> bool:
    """Linux: is the Vulkan loader installed (needed by the Vulkan llama.cpp build)?"""
    if not _plat.is_linux():
        return True
    for d in ("/usr/lib/x86_64-linux-gnu", "/usr/lib/aarch64-linux-gnu", "/usr/lib64", "/usr/lib"):
        if Path(d, "libvulkan.so.1").exists():
            return True
    return "libvulkan.so.1" in _run(["ldconfig", "-p"])
