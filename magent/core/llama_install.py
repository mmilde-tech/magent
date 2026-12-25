# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Download the right official llama.cpp build for this machine (Windows, macOS, Linux).

Builds come from https://github.com/ggml-org/llama.cpp/releases. Every file is checked against the SHA-256
digest GitHub publishes for it before it is unpacked. Archives are unpacked with path checks (no file may
land outside the target folder).
"""

from __future__ import annotations

import shutil
import stat
import tarfile
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from magent.core.downloads import DownloadError, ProgressFn, download, http_json
from magent.platform import is_posix
from magent.platform.binaries import exe_name
from magent.platform.hardware import Hardware, has_vulkan_loader

RELEASES_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15"


class InstallError(DownloadError):
    pass


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int
    sha256: str  # "" when GitHub did not publish a digest


@dataclass(frozen=True)
class Release:
    tag: str
    assets: tuple[Asset, ...]


# variant -> (os, arch, required asset name endings); "cudart:" entries are the CUDA runtime libraries.
VARIANTS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "win-cuda": ("windows", "x64", ("-bin-win-cuda-12.4-x64.zip", "cudart:-bin-win-cuda-12.4-x64.zip")),
    "win-vulkan": ("windows", "x64", ("-bin-win-vulkan-x64.zip",)),
    "win-cpu": ("windows", "x64", ("-bin-win-cpu-x64.zip",)),
    "win-vulkan-arm64": ("windows", "arm64", ("-bin-win-vulkan-arm64.zip",)),
    "win-cpu-arm64": ("windows", "arm64", ("-bin-win-cpu-arm64.zip",)),
    "macos-metal": ("macos", "arm64", ("-bin-macos-arm64.tar.gz",)),
    "linux-cuda": (
        "linux",
        "x64",
        ("-bin-ubuntu-cuda-12.8-x64.tar.gz", "cudart:-bin-ubuntu-cuda-12.8-x64.tar.gz"),
    ),
    "linux-vulkan": ("linux", "x64", ("-bin-ubuntu-vulkan-x64.tar.gz",)),
    "linux-cpu": ("linux", "x64", ("-bin-ubuntu-x64.tar.gz",)),
    "linux-vulkan-arm64": ("linux", "arm64", ("-bin-ubuntu-vulkan-arm64.tar.gz",)),
    "linux-cpu-arm64": ("linux", "arm64", ("-bin-ubuntu-arm64.tar.gz",)),
}


def choose_variant(hw: Hardware) -> str | None:
    """Best build for ``hw``; None when there is no official build (e.g. Intel Mac → Homebrew)."""
    if hw.os == "macos":
        return "macos-metal" if hw.arch == "arm64" else None
    if hw.os == "windows":
        if hw.arch == "arm64":
            return "win-vulkan-arm64"
        return "win-cuda" if hw.nvidia else "win-vulkan"
    if hw.os == "linux":
        if hw.arch not in ("x64", "arm64"):
            return None
        suffix = "-arm64" if hw.arch == "arm64" else ""
        # CUDA builds are ~800 MB with runtime; Vulkan runs on NVIDIA, AMD and Intel drivers alike.
        return f"linux-vulkan{suffix}" if has_vulkan_loader() else f"linux-cpu{suffix}"
    return None


def variants_for(os_name: str, arch: str) -> list[str]:
    return [v for v, (o, a, _) in VARIANTS.items() if o == os_name and a == arch]


def select_assets(variant: str, release: Release) -> list[Asset]:
    if variant not in VARIANTS:
        raise InstallError(f"Unknown llama.cpp build variant: {variant}")
    chosen: list[Asset] = []
    for ending in VARIANTS[variant][2]:
        cudart = ending.startswith("cudart:")
        suffix = ending.split(":", 1)[1] if cudart else ending
        prefix = "cudart-" if cudart else "llama-"
        match = next(
            (a for a in release.assets if a.name.startswith(prefix) and a.name.endswith(suffix)), None
        )
        if match is None:
            raise InstallError(f"llama.cpp {release.tag} has no file ending in {suffix!r}")
        chosen.append(match)
    return chosen


def parse_releases(data: list[dict]) -> list[Release]:
    out = []
    for r in data:
        assets = tuple(
            Asset(
                name=str(a.get("name", "")),
                url=str(a.get("browser_download_url", "")),
                size=int(a.get("size") or 0),
                sha256=str(a.get("digest") or "").removeprefix("sha256:"),
            )
            for a in r.get("assets") or []
        )
        out.append(Release(tag=str(r.get("tag_name", "")), assets=assets))
    return out


def newest_build(releases: list[Release]) -> Release:
    """llama.cpp tags every build as a pre-release; 'latest' may be an empty marker release."""
    for rel in releases:
        if sum(1 for a in rel.assets if a.name.startswith("llama-")) >= 5:
            return rel
    raise InstallError("No llama.cpp release with binaries found on GitHub")


def fetch_releases() -> list[Release]:
    data = http_json(RELEASES_API)
    if not isinstance(data, list):
        raise InstallError("Unexpected answer from the GitHub releases API")
    return parse_releases(data)


def _inside(root: Path, target: Path) -> bool:
    root = root.resolve()
    target = target.resolve()
    return target == root or root in target.parents


def safe_extract(archive: Path, dest: Path) -> None:
    """Unpack .zip / .tar.gz into ``dest``; refuses absolute paths, ``..`` and links that leave ``dest``."""
    dest.mkdir(parents=True, exist_ok=True)
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            for member in zf.infolist():
                if not _inside(dest, dest / member.filename):
                    raise InstallError(f"Unsafe path in archive: {member.filename}")
            zf.extractall(dest)
        return
    with tarfile.open(archive, "r:*") as tf:
        for member in tf.getmembers():
            if not _inside(dest, dest / member.name):
                raise InstallError(f"Unsafe path in archive: {member.name}")
            if (member.issym() or member.islnk()) and not _inside(
                dest, (dest / member.name).parent / member.linkname
            ):
                raise InstallError(f"Unsafe link in archive: {member.name}")
        if hasattr(tarfile, "data_filter"):
            tf.extractall(dest, filter="tar")
        else:  # pragma: no cover — Python < 3.11.4
            tf.extractall(dest)


def find_server(root: Path) -> Path | None:
    name = exe_name("llama-server")
    hits = sorted(root.rglob(name), key=lambda p: len(p.parts))
    return hits[0] if hits else None


def install(
    variant: str,
    dest_root: Path,
    *,
    say: Callable[[str], None] = print,
    progress: ProgressFn | None = None,
    releases: list[Release] | None = None,
) -> Path:
    """Download + verify + unpack ``variant`` into ``dest_root/<tag>-<variant>/``; returns llama-server."""
    rel = newest_build(releases if releases is not None else fetch_releases())
    target = dest_root / f"{rel.tag}-{variant}"
    existing = find_server(target) if target.is_dir() else None
    if existing:
        say(f"llama.cpp {rel.tag} ({variant}) is already installed.")
        return existing
    assets = select_assets(variant, rel)
    with tempfile.TemporaryDirectory(prefix="magent-llama-") as td:
        for asset in assets:
            say(f"Downloading {asset.name} ({asset.size / 1048576:.0f} MB) ...")
            archive = download(
                asset.url, Path(td) / asset.name, sha256=asset.sha256, size=asset.size, progress=progress
            )
            safe_extract(archive, target)
    server = find_server(target)
    if server is None:
        shutil.rmtree(target, ignore_errors=True)
        raise InstallError(f"llama-server not found in the {rel.tag} download")
    if is_posix():
        for f in server.parent.iterdir():
            if f.is_file() and (f.name.startswith("llama-") or f.suffix in ("", ".so", ".dylib")):
                f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return server
