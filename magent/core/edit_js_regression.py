# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Revert web edits that add new index.html JS errors vs turn baseline (brief 2.3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from magent import config
from magent.core.edit_result_enrich import revert_region_excerpt
from magent.security.backups import BackupStore
from magent.security.protected_paths import normalize_rel_path
from magent.tools.web_console_probe import new_js_errors_since_baseline, probe_entry_page_js_errors

_WEB_SUFFIXES = frozenset({".js", ".mjs", ".cjs", ".html", ".htm", ".css", ".scss"})


def _is_web_surface_path(path: str) -> bool:
    return Path(path).suffix.lower() in _WEB_SUFFIXES


def maybe_revert_js_regression(
    workspace: Path,
    path: str,
    result: dict[str, Any],
    *,
    baseline_page_errors: list[str] | None,
    backups: BackupStore | None,
    before_text: str | None,
    probe_cache: dict[str, Any] | None,
) -> dict[str, Any]:
    if not config.EDIT_REVERT_ON_JS_REGRESSION:
        return result
    if result.get("reverted"):
        return result
    if not result.get("success") or not path or not _is_web_surface_path(path):
        return result
    sc = result.get("syntax_check") or {}
    if sc.get("valid") is False:
        return result
    if baseline_page_errors is None:
        return result
    probe = probe_cache if probe_cache is not None else probe_entry_page_js_errors(workspace)
    if not probe.get("success"):
        return result
    new_errs = new_js_errors_since_baseline(
        baseline_page_errors, list(probe.get("errors") or [])
    )
    if not new_errs:
        out = dict(result)
        if probe.get("errors"):
            out["js_probe"] = {"errors": probe["errors"], "new_since_baseline": []}
        return out
    if not backups or before_text is None:
        out = dict(result)
        out["warning"] = (
            (out.get("warning") or "")
            + f" New JS runtime error(s) after edit: {new_errs[0][:200]}"
        ).strip()
        out["js_probe"] = {"errors": probe.get("errors"), "new_since_baseline": new_errs}
        return out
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
            "Edit caused new JavaScript errors in the browser and revert failed: "
            + str(rev.get("error", "unknown"))
        )
        out["js_probe"] = {"new_since_baseline": new_errs}
        return out
    out = dict(result)
    out["success"] = False
    out["reverted"] = True
    out["error"] = (
        "Edit reverted — index.html now reports new uncaught JS error(s) vs turn start. "
        f"Example: {new_errs[0][:240]}. "
        "read_file the script, fix wiring, validate_syntax, then edit again. "
        "Removing or replacing a whole block? Do it in one edit_file: old_string = its first "
        "line, end_string = its last line — partial removals always break the script."
    )
    out["js_probe"] = {
        "baseline_errors": list(baseline_page_errors),
        "current_errors": probe.get("errors"),
        "new_since_baseline": new_errs,
    }
    out["revert_excerpt"] = revert_region_excerpt(
        workspace, norm, backups=backups, before_text=before_text, after_text=attempted_after
    )
    return out