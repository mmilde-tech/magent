# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Optional workspace `.local-agent/runtime-verify.yaml` for gate + doctor."""

from __future__ import annotations

import fnmatch
from pathlib import Path
from typing import Any

import yaml

from magent import config
from magent.tools.runtime_assertions import run_runtime_assertions

_RUNTIME_FILE = ".local-agent/runtime-verify.yaml"


def runtime_verify_path(workspace: Path) -> Path:
    return workspace / _RUNTIME_FILE


def load_runtime_verify_config(workspace: Path) -> dict[str, Any] | None:
    path = runtime_verify_path(workspace)
    if not path.is_file():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def _expand_brace_globs(pattern: str) -> list[str]:
    """Expand `*.{js,css}` into `*.js`, `*.css` (bash-style, one level)."""
    if "{" not in pattern or "}" not in pattern:
        return [pattern]
    pre, rest = pattern.split("{", 1)
    alts, post = rest.split("}", 1)
    return [pre + alt.strip() + post for alt in alts.split(",") if alt.strip()]


def _touch_matches(pattern: str | None, touched: set[str]) -> bool:
    if not pattern:
        return bool(touched)
    pat = pattern.replace("\\", "/")
    globs = _expand_brace_globs(pat)
    for rel in touched:
        norm = rel.replace("\\", "/")
        for g in globs:
            if fnmatch.fnmatch(norm, g):
                return True
    return False


def evaluate_runtime_verify_gate(
    workspace: Path,
    touched_paths: set[str] | list[str],
) -> dict[str, Any]:
    """Run YAML suites that match edited files."""
    from magent.core.browser_proof import has_assertion

    cfg = load_runtime_verify_config(workspace)
    if not cfg:
        return {"ran": False, "passed": True, "suites": []}
    suites = cfg.get("suites")
    if not isinstance(suites, list):
        return {"ran": False, "passed": True, "suites": []}
    touched = {p.replace("\\", "/") for p in touched_paths}
    results: list[dict[str, Any]] = []
    failures: list[str] = []
    checks_behavior = False
    for suite in suites:
        if not isinstance(suite, dict):
            continue
        when = suite.get("when_touched")
        if touched and not _touch_matches(str(when) if when else None, touched):
            continue
        page = str(suite.get("page") or "index.html")
        steps = suite.get("steps")
        if not isinstance(steps, list):
            continue
        name = str(suite.get("name") or page)
        out = run_runtime_assertions(workspace, page, steps)
        results.append({"name": name, **out})
        checks_behavior = checks_behavior or (bool(out.get("passed")) and has_assertion(steps))
        if not out.get("success"):
            err = str(out.get("error") or "runtime verify error")
            if config.RUNTIME_VERIFY_SKIP_UNAVAILABLE and "Playwright" in err:
                continue
            failures.append(f"[{name}] {err}")
            continue
        if not out.get("passed"):
            for f in out.get("failures") or []:
                failures.append(f"[{name}] {f}")
    if not results:
        return {"ran": False, "passed": True, "suites": []}
    return {
        "ran": True,
        "passed": not failures,
        "failures": failures,
        "checks_behavior": checks_behavior,
        "suites": results,
    }


def doctor_runtime_verify_lines(workspace: Path) -> list[str]:
    from magent.tools.runtime_verify_bootstrap import doctor_auto_runtime_lines

    lines = doctor_auto_runtime_lines(workspace)
    path = runtime_verify_path(workspace)
    if path.is_file():
        cfg = load_runtime_verify_config(workspace)
        n = len(cfg.get("suites") or []) if cfg else 0
        managed = (cfg or {}).get("magent_managed")
        tag = " (magent-managed)" if managed else ""
        lines.append(f"runtime-verify.yaml: {n} suite(s) at {_RUNTIME_FILE}{tag}")
    else:
        lines.append(
            f"runtime-verify.yaml: not on disk — auto-bootstrap on web-repair turns when index.html has controls"
        )
    return lines


def runtime_verify_gate_nudge_message(result: dict[str, Any]) -> str:
    lines = [
        "Runtime behavioral checks failed (.local-agent/runtime-verify.yaml).",
        "Static syntax/smoke can pass while preview/DOM/CSSOM is wrong — e.g. assign backgroundImage",
        "without a trailing ';', or call update handlers after fixing JS.",
        "read_file the script → fix wiring (event delegation, updateGradient) → verify_runtime or ensure_runtime_verify.",
    ]
    for f in (result.get("failures") or [])[:8]:
        lines.append(f"  • {f}")
    return "\n".join(lines)