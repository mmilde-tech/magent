# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Optional project-wide checks (tsc) when TS files were edited."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from tools.validator_capabilities import (
    find_tsconfig,
    resolve_project_eslint,
    resolve_project_tsc,
    workspace_has_eslint_config,
)

_ESLINT_SUFFIXES = frozenset({".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"})


def _run_tsc(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    kw: dict = {"capture_output": True, "text": True, "timeout": 180}
    if sys.platform == "win32":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(argv, cwd=cwd, **kw)


@dataclass
class ProjectTypecheckReport:
    ran: bool = False
    passed: bool = True
    tsconfig: str | None = None
    failures: list[dict] = field(default_factory=list)

    def nudge_message(self) -> str:
        lines = [
            "Project TypeScript check (tsc --noEmit) failed after your edits.",
            "Fix compile errors — prioritize files you touched this turn.",
        ]
        for item in self.failures[:6]:
            lines.append(f"- {item.get('path', 'project')}: {item.get('error', '')[:400]}")
        return "\n".join(lines)


def evaluate_project_typecheck(
    workspace: Path,
    touched_paths: set[str] | list[str],
) -> ProjectTypecheckReport:
    touched = [p.replace("\\", "/") for p in touched_paths]
    ts_touched = [p for p in touched if p.lower().endswith((".ts", ".tsx"))]
    if not ts_touched:
        return ProjectTypecheckReport()
    anchor = workspace / ts_touched[0]
    tsconfig = find_tsconfig(workspace, anchor)
    tsc_argv = resolve_project_tsc(workspace)
    if not tsc_argv or not tsconfig:
        return ProjectTypecheckReport(passed=True)
    cmd = [*tsc_argv, "--noEmit", "-p", str(tsconfig)]
    try:
        completed = _run_tsc(cmd, tsconfig.parent)
    except (OSError, subprocess.TimeoutExpired) as e:
        return ProjectTypecheckReport(
            ran=True,
            passed=False,
            tsconfig=str(tsconfig.relative_to(workspace.resolve())).replace("\\", "/"),
            failures=[{"path": "tsconfig", "error": str(e)}],
        )
    if completed.returncode == 0:
        return ProjectTypecheckReport(
            ran=True,
            passed=True,
            tsconfig=str(tsconfig.relative_to(workspace.resolve())).replace("\\", "/"),
        )
    raw = (completed.stderr or completed.stdout or "tsc failed").strip()
    segments = raw.splitlines()
    failures: list[dict] = []
    for rel in ts_touched:
        hits = [ln for ln in segments if rel in ln.replace("\\", "/")]
        if hits:
            failures.append(
                {
                    "path": rel,
                    "error": "\n".join(hits[:5])[:1500],
                }
            )
    if not failures:
        failures.append(
            {
                "path": "project",
                "error": raw[:2000],
            }
        )
    return ProjectTypecheckReport(
        ran=True,
        passed=False,
        tsconfig=str(tsconfig.relative_to(workspace.resolve())).replace("\\", "/"),
        failures=failures,
    )


def eslint_failures_for_touched(
    workspace: Path,
    touched_paths: set[str] | list[str],
) -> list[dict]:
    """Run eslint on touched JS/TS files when the project has eslint config."""
    if not workspace_has_eslint_config(workspace):
        return []
    touched = [p.replace("\\", "/") for p in touched_paths]
    lint_paths = [
        p
        for p in touched
        if Path(p).suffix.lower() in _ESLINT_SUFFIXES and (workspace / p).is_file()
    ]
    if not lint_paths:
        return []
    eslint_argv = resolve_project_eslint(workspace)
    if not eslint_argv:
        return []
    cmd = [
        *eslint_argv,
        "--no-error-on-unmatched-pattern",
        "--max-warnings",
        "0",
        "--format",
        "unix",
        *lint_paths,
    ]
    try:
        completed = _run_tsc(cmd, workspace.resolve())
    except (OSError, subprocess.TimeoutExpired) as e:
        return [
            {
                "path": lint_paths[0],
                "language": "eslint",
                "error": str(e),
            }
        ]
    if completed.returncode == 0:
        return []
    raw = (completed.stderr or completed.stdout or "eslint failed").strip()
    failures: list[dict] = []
    for rel in lint_paths:
        hits = [ln for ln in raw.splitlines() if rel in ln.replace("\\", "/")]
        if hits:
            failures.append(
                {
                    "path": rel,
                    "language": "eslint",
                    "error": "\n".join(hits[:8])[:2000],
                }
            )
    if not failures:
        failures.append(
            {
                "path": lint_paths[0],
                "language": "eslint",
                "error": raw[:2000],
            }
        )
    return failures