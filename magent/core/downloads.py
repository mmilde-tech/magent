# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""HTTPS downloads for ``magent setup``: resume, progress, SHA-256 check. Used only when the user runs setup."""

from __future__ import annotations

import hashlib
import json
import urllib.request
from collections.abc import Callable
from pathlib import Path

CLIENT_NAME = "magent-setup"

ProgressFn = Callable[[int, int], None]


class DownloadError(RuntimeError):
    pass


def http_json(url: str, *, timeout: float = 30) -> object:
    req = urllib.request.Request(url, headers={"User-Agent": CLIENT_NAME, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(
    url: str, dest: Path, *, sha256: str = "", size: int = 0, progress: ProgressFn | None = None
) -> Path:
    """Download ``url`` to ``dest`` (resumes ``dest.part``); verify ``sha256`` when given."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and (not sha256 or file_sha256(dest) == sha256):
        return dest
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    if size and have >= size:
        have = 0
        part.unlink(missing_ok=True)
    headers = {"User-Agent": CLIENT_NAME}
    if have:
        headers["Range"] = f"bytes={have}-"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        if have and resp.status != 206:  # server ignored Range: start over
            have = 0
        total = size or (int(resp.headers.get("Content-Length") or 0) + have)
        with part.open("ab" if have else "wb") as fh:
            done = have
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    if sha256:
        got = file_sha256(part)
        if got != sha256:
            part.unlink(missing_ok=True)
            raise DownloadError(f"Checksum mismatch for {dest.name} (download corrupted or tampered with)")
    part.replace(dest)
    return dest


def progress_printer(label: str = "") -> ProgressFn:
    """Single-line percentage for terminals."""
    last = [-1]

    def _p(done: int, total: int) -> None:
        if total <= 0:
            return
        pct = int(done * 100 / total)
        if pct != last[0]:
            last[0] = pct
            end = "\n" if pct >= 100 else ""
            print(f"\r  {label}{pct:3d}%  {done / 1048576:,.0f} / {total / 1048576:,.0f} MB", end=end, flush=True)

    return _p
