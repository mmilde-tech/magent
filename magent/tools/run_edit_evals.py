# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Run edit-repair eval harness for any workspace (+ optional project fixtures)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from magent.config import PermissionMode
from magent.evals.edit_repair.discover import (
    is_magent_source_workspace,
    list_all_fixtures,
    magent_install_root,
    resolve_edit_eval_scope,
)
from magent.evals.edit_repair.runner import run_plumbing
from magent.evals.edit_repair.workspace_check import (
    WorkspaceCheckResult,
    run_workspace_edit_check,
    workspace_check_to_dict,
)
from magent.security.permissions import can_write

MAX_OUTPUT = 24_000
DEFAULT_TIMEOUT = 300
LIVE_TIMEOUT = 3600


def find_edit_eval_repo(workspace: Path) -> Path | None:
    """Backward compat: mAgent source tree from workspace, else install root always exists."""
    w = workspace.resolve()
    for root in (w, *w.parents):
        if (root / "scripts" / "run_edit_evals.py").is_file():
            return root
    install = magent_install_root()
    if (install / "scripts" / "run_edit_evals.py").is_file():
        return install
    return None


def _format_lines(stdout: str, stderr: str) -> str:
    parts = [stdout.strip(), stderr.strip()]
    return "\n".join(p for p in parts if p)[:MAX_OUTPUT]


def _run_fixture_plumbing(scope, fixture: str | None) -> dict:
    names = list_all_fixtures(scope)
    if fixture:
        names = [p for p in names if p.name == fixture.strip()]
    rows = [run_plumbing(p) for p in names]
    bad = [r for r in rows if not r.must_still_pass_on_broken or not r.check_passes_on_broken_fixture]
    ok = not bad if rows else True
    return {
        "fixture_rows": [r.__dict__ for r in rows],
        "fixtures_run": len(rows),
        "success": ok,
        "no_fixtures": not rows,
    }


def tool_run_edit_evals(
    workspace: Path,
    *,
    mode: str = "plumbing",
    fixture: str | None = None,
    runs: int = 1,
    write_baseline: bool = False,
    permission: PermissionMode = PermissionMode.EDIT,
    timeout_sec: int | None = None,
    touched_paths: list[str] | None = None,
    include_bundled_fixtures: bool | None = None,
    run_project_tests: bool | None = None,
) -> dict:
    mode_norm = (mode or "plumbing").strip().lower()
    if mode_norm == "live" and not can_write(permission):
        return {
            "success": False,
            "error": "run_edit_evals live mode requires EDIT or FULL ACCESS (/permissions).",
        }
    if mode_norm not in ("plumbing", "suite", "live", "workspace"):
        return {
            "success": False,
            "error": f"Unknown mode {mode!r}; use plumbing, workspace, suite, or live.",
        }

    ws = workspace.resolve()
    install = find_edit_eval_repo(ws)
    if install is None:
        return {"success": False, "error": "mAgent install root not found."}

    scope = resolve_edit_eval_scope(ws, include_bundled=include_bundled_fixtures)

    from magent import config as magent_config

    tests_flag = (
        run_project_tests
        if run_project_tests is not None
        else magent_config.EDIT_EVALS_INCLUDE_TESTS
    )

    if mode_norm == "workspace":
        row = run_workspace_edit_check(
            ws,
            touched_paths=touched_paths,
            run_tests=bool(tests_flag),
        )
        payload = workspace_check_to_dict(row)
        text = row.message
        if row.syntax_failed:
            for f in row.syntax_failed[:10]:
                text += f"\n  FAIL {f['path']}: {f['error'][:200]}"
        if row.test_output and row.tests_ran:
            text += "\n" + row.test_output[:4000]
        return {
            "success": row.success,
            "mode": "workspace",
            "workspace": str(ws),
            "json": payload,
            "output": text,
            "error": None if row.success else row.message,
        }

    if mode_norm == "suite":
        if is_magent_source_workspace(ws):
            cmd = [sys.executable, str(install / "scripts" / "run_evals.py"), "--suite", "edit_repair", "-q"]
        else:
            from magent.tools.run_tests import tool_run_tests

            return tool_run_tests(
                ws,
                ".",
                permission,
                timeout_sec=int(timeout_sec or DEFAULT_TIMEOUT),
            )
        timeout = max(30, min(int(timeout_sec or DEFAULT_TIMEOUT), LIVE_TIMEOUT))
        completed = subprocess.run(
            cmd,
            cwd=install if is_magent_source_workspace(ws) else ws,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        text = _format_lines(completed.stdout, completed.stderr)
        ok = completed.returncode == 0
        return {
            "success": ok,
            "mode": "suite",
            "command": " ".join(cmd),
            "exit_code": completed.returncode,
            "output": text,
            "error": None if ok else f"Suite failed (exit {completed.returncode}).",
        }

    if mode_norm == "plumbing":
        fix = _run_fixture_plumbing(scope, fixture)
        if touched_paths:
            ws_row = run_workspace_edit_check(
                ws,
                touched_paths=touched_paths,
                run_tests=False,
            )
        else:
            ws_row = WorkspaceCheckResult(
                success=True,
                message="Workspace syntax: skipped (plumbing uses touched files or mode=workspace for full scan).",
            )
        lines: list[str] = []
        if fix["no_fixtures"]:
            lines.append("No edit-repair fixtures in this project (add .local-agent/edit_repair/fixtures/).")
        else:
            for row in fix["fixture_rows"]:
                lines.append(
                    f"{row['fixture']}: broken_ok={row['check_passes_on_broken_fixture']} "
                    f"guard={row['must_still_pass_on_broken']}"
                )
        lines.append(ws_row.message)
        for f in ws_row.syntax_failed[:10]:
            lines.append(f"  syntax FAIL {f['path']}: {f['error'][:160]}")
        fixture_ok = fix["success"] if not fix["no_fixtures"] else True
        ok = fixture_ok and ws_row.success
        if (
            ok
            and not fix["no_fixtures"]
            and magent_config.EDIT_EVALS_AUTO_WRITE_BASELINE
            and is_magent_source_workspace(ws)
        ):
            try:
                from magent.evals.edit_repair.runner import run_plumbing, write_plumbing_baseline

                rows = [run_plumbing(p) for p in list_all_fixtures(scope)]
                write_plumbing_baseline(rows)
            except OSError:
                pass
        return {
            "success": ok,
            "mode": "plumbing",
            "workspace": str(ws),
            "fixtures": fix,
            "workspace_check": workspace_check_to_dict(ws_row),
            "output": "\n".join(lines),
            "json": {"fixtures": fix, "workspace": workspace_check_to_dict(ws_row)},
            "error": None if ok else "Plumbing or workspace syntax check failed.",
        }

    cmd = [
        sys.executable,
        str(install / "scripts" / "run_edit_evals.py"),
        "--live",
        "--runs",
        str(max(1, min(int(runs), 5))),
    ]
    if write_baseline:
        cmd.append("--write-baseline")
    if fixture:
        cmd.extend(["--fixture", fixture.strip()])
    cmd.extend(["--workspace", str(ws)])
    if include_bundled_fixtures is False:
        cmd.append("--no-bundled")
    cmd.append("--json")

    timeout = max(30, min(int(timeout_sec or LIVE_TIMEOUT), LIVE_TIMEOUT))
    try:
        completed = subprocess.run(
            cmd,
            cwd=install,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": f"Edit evals timed out after {timeout}s",
            "mode": mode_norm,
            "command": " ".join(cmd),
        }

    stdout = completed.stdout or ""
    stderr = completed.stderr or ""
    text = _format_lines(stdout, stderr)
    ok = completed.returncode == 0
    out: dict = {
        "success": ok,
        "mode": "live",
        "workspace": str(ws),
        "install_root": str(install),
        "command": " ".join(cmd),
        "exit_code": completed.returncode,
        "output": text,
        "error": None if ok else f"Live edit evals failed (exit {completed.returncode}).",
    }
    if stdout.strip():
        try:
            out["json"] = json.loads(stdout)
        except json.JSONDecodeError:
            pass
    return out