# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Generic post-edit checks for any workspace (no fixture harness required)."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

_SYNTAX_EXTS = frozenset(
    {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".html", ".htm", ".css", ".scss", ".json", ".yaml", ".yml"}
)


@dataclass
class WorkspaceCheckResult:
    success: bool
    syntax_checked: int = 0
    syntax_failed: list[dict] = field(default_factory=list)
    tests_ran: bool = False
    tests_passed: bool | None = None
    test_output: str = ""
    message: str = ""


def _norm_paths(workspace: Path, paths: list[str] | None) -> list[str]:
    if paths:
        return [p.replace("\\", "/") for p in paths if p]
    out: list[str] = []
    for ext in _SYNTAX_EXTS:
        for p in workspace.rglob(f"*{ext}"):
            rel = p.relative_to(workspace).as_posix()
            if any(part.startswith(".") for part in p.relative_to(workspace).parts):
                continue
            if "node_modules" in rel or "__pycache__" in rel or ".venv" in rel:
                continue
            out.append(rel)
            if len(out) >= 40:
                return out
    return out


def run_workspace_edit_check(
    workspace: Path,
    *,
    touched_paths: list[str] | None = None,
    run_tests: bool = False,
    max_syntax_files: int = 60,
) -> WorkspaceCheckResult:
    """Syntax-validate touched (or a small sample of) project files; optional pytest."""
    from tools.verification import tool_validate_syntax

    ws = workspace.resolve()
    candidates = _norm_paths(ws, touched_paths)
    if touched_paths:
        existing = []
        for rel in candidates[:max_syntax_files]:
            if (ws / rel).is_file():
                existing.append(rel)
        candidates = existing
    else:
        candidates = candidates[: min(max_syntax_files, 40)]

    failed: list[dict] = []
    checked = 0
    for rel in candidates:
        if not any(rel.lower().endswith(e) for e in _SYNTAX_EXTS):
            continue
        checked += 1
        r = tool_validate_syntax(ws, rel)
        if r.get("valid") is False:
            failed.append({"path": rel, "error": (r.get("error") or "?")[:500]})

    tests_passed: bool | None = None
    test_output = ""
    tests_ran = False
    if run_tests and (
        (ws / "tests").is_dir() or (ws / "pytest.ini").is_file() or _has_pytest(ws)
    ):
        tests_ran = True
        cmd = [sys.executable, "-m", "pytest", "-q", "--tb=line", "-x", "--maxfail=1"]
        try:
            p = subprocess.run(
                cmd,
                cwd=ws,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
            )
            test_output = ((p.stdout or "") + (p.stderr or ""))[:8000]
            tests_passed = p.returncode == 0
        except subprocess.TimeoutExpired:
            tests_passed = False
            test_output = "pytest timed out after 300s"

    ok = not failed and (tests_passed is not False)
    msg_parts = [f"Checked syntax on {checked} file(s)."]
    if failed:
        msg_parts.append(f"{len(failed)} syntax failure(s).")
    if tests_ran:
        msg_parts.append("Tests: " + ("passed" if tests_passed else "failed"))
    return WorkspaceCheckResult(
        success=ok,
        syntax_checked=checked,
        syntax_failed=failed,
        tests_ran=tests_ran,
        tests_passed=tests_passed,
        test_output=test_output,
        message=" ".join(msg_parts),
    )


def _has_pytest(workspace: Path) -> bool:
    if (workspace / "pytest.ini").is_file():
        return True
    if (workspace / "pyproject.toml").is_file():
        try:
            text = (workspace / "pyproject.toml").read_text(encoding="utf-8")
        except OSError:
            return False
        return "[tool.pytest" in text
    return False


def workspace_check_to_dict(row: WorkspaceCheckResult) -> dict:
    return {
        "kind": "workspace",
        "success": row.success,
        "syntax_checked": row.syntax_checked,
        "syntax_failed": row.syntax_failed,
        "tests_ran": row.tests_ran,
        "tests_passed": row.tests_passed,
        "message": row.message,
        "test_output": row.test_output[:4000] if row.test_output else "",
    }