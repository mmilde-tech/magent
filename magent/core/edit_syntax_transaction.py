# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Revert edits that introduce syntax errors on previously valid files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from magent import config
from magent.core.edit_result_enrich import revert_region_excerpt
from magent.core.file_digest import file_content_digest
from magent.security.backups import BackupStore
from magent.security.protected_paths import normalize_rel_path
from magent.tools import verification as verify_tools


WRITE_GUARD_TOOLS = frozenset(
    {"write_file", "edit_file", "apply_patch", "replace_lines", "replace_block"}
)


def _cache_key(workspace: Path, rel: str) -> str | None:
    norm = normalize_rel_path(rel) or rel.replace("\\", "/")
    target = workspace / norm
    if not target.is_file():
        return None
    digest = file_content_digest(target)
    if not digest:
        return None
    return f"{norm.lower()}:{digest}"


def syntax_valid_before_edit(
    workspace: Path,
    path: str,
    cache: dict[str, bool | None],
) -> bool | None:
    """Return True/False if known; None if file missing or check unavailable."""
    key = _cache_key(workspace, path)
    if not key:
        return None
    if key in cache:
        return cache[key]
    ext = Path(path).suffix.lower()
    if ext not in verify_tools.SYNTAX_CHECK_EXTENSIONS:
        return None
    check = verify_tools.tool_validate_syntax(workspace, path)
    valid = check.get("valid")
    cache[key] = valid if isinstance(valid, bool) else None
    return cache[key]


def maybe_revert_syntax_regression(
    workspace: Path,
    path: str,
    result: dict[str, Any],
    *,
    valid_before: bool | None,
    backups: BackupStore | None,
    before_text: str | None,
) -> dict[str, Any]:
    """If edit broke a file that was valid, rollback bytes and fail the tool result."""
    if not config.EDIT_REVERT_ON_SYNTAX_REGRESSION:
        return result
    if not result.get("success") or not path:
        return result
    sc = result.get("syntax_check") or {}
    valid_after = sc.get("valid")
    if valid_before is not True or valid_after is not False:
        if valid_before is False and valid_after is False:
            errs = sc.get("errors") or []
            if len(errs) > 3:
                out = dict(result)
                out["warning"] = (
                    (out.get("warning") or "")
                    + " File was already invalid; edit did not improve syntax."
                ).strip()
                return out
        return result
    if not backups:
        return result
    norm = normalize_rel_path(path) or path.replace("\\", "/")
    try:
        attempted_after = (workspace / norm).read_text(encoding="utf-8", errors="replace")
    except OSError:
        attempted_after = ""
    rev = backups.restore_last(norm)
    if not rev.get("success"):
        out = dict(result)
        out["success"] = False
        out["reverted"] = False
        out["error"] = (
            "Edit introduced syntax errors and automatic revert failed: "
            + str(rev.get("error", "unknown"))
        )
        out["syntax_check"] = sc
        return out
    excerpt = ""
    if before_text is not None and attempted_after:
        excerpt = revert_region_excerpt(
            workspace,
            norm,
            backups=backups,
            before_text=before_text,
            after_text=attempted_after,
        )
    issues = sc.get("errors") or []
    err_lines = "; ".join(str(i) for i in issues[:8])
    out = dict(result)
    out["success"] = False
    out["reverted"] = True
    out["error"] = (
        "Edit reverted: syntax_check failed on a file that was valid before this edit. "
        f"{err_lines}".strip()
    )
    ext = Path(path).suffix.lower()
    joined = err_lines.lower()
    if ext in (".html", ".htm") and (
        "does not match" in joined or "tag" in joined
    ):
        out["hint"] = (
            "HTML tag nesting is inconsistent — every edit must leave matching open/close tags. "
            "To remove or replace a whole element (e.g. a <script> block), use one edit_file "
            "with old_string = its opening line and end_string = its closing line."
        )
    out["syntax_check"] = sc
    out["attempted_excerpt"] = excerpt
    out.pop("warning", None)
    return out