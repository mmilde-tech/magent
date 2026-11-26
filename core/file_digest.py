# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Short content hash for stale-read detection after external edits."""

from __future__ import annotations

import hashlib
from pathlib import Path

from security.protected_paths import normalize_rel_path


def file_content_digest(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    return hashlib.sha256(data).hexdigest()[:16]


def record_path_read_digest(
    digests: dict[str, str],
    workspace: Path,
    rel_path: str,
) -> None:
    norm = normalize_rel_path(rel_path)
    if not norm:
        return
    target = workspace / norm
    if not target.is_file():
        return
    digest = file_content_digest(target)
    if digest:
        digests[norm.lower()] = digest