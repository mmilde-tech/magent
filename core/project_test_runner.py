# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Detect and run project-native test / check commands (not mAgent's interpreter)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

OUTPUT_MAX = 4000
_MAX_FAILED_IDS = 30
_PYTEST_FAILED = re.compile(r"^FAILED\s+(\S+)", re.MULTILINE)
_PYTEST_PASSED_LINE = re.compile(
    r"^(?:PASSED\s+(\S+::\S+)|(\S+::\S+)\s+PASSED)",
    re.MULTILINE,
)


@dataclass
class TestRunnerSpec:
    runner: str
    argv: list[str]
    cwd: Path | None = None


@dataclass
class TestRunOutcome:
    success: bool
    runner: str
    command: str
    exit_code: int
    passed_ids: list[str] = field(default_factory=list)
    failed_ids: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    output_tail: str = ""
    skipped: bool = False
    skip_reason: str = ""


def resolve_project_python(workspace: Path) -> list[str]:
    ws = workspace.resolve()
    for rel in (".venv", "venv", ".virtualenv"):
        base = ws / rel
        if not base.is_dir():
            continue
        for sub in ("Scripts/python.exe", "Scripts/python", "bin/python3", "bin/python"):
            exe = base / sub
            if exe.is_file():
                return [str(exe)]
    if shutil.which("python"):
        return ["python"]
    if shutil.which("python3"):
        return ["python3"]
    return ["python"]


def _npm_runner(workspace: Path) -> tuple[list[str], str] | None:
    pkg = workspace / "package.json"
    if not pkg.is_file():
        return None
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    scripts = data.get("scripts") or {}
    if not scripts.get("test") or is_npm_placeholder_test(str(scripts["test"])):
        return None
    if (workspace / "pnpm-lock.yaml").is_file() and shutil.which("pnpm"):
        return (["pnpm", "test"], "npm")
    if (workspace / "yarn.lock").is_file() and shutil.which("yarn"):
        return (["yarn", "test"], "npm")
    if shutil.which("npm"):
        return (["npm", "test"], "npm")
    return None


def is_npm_placeholder_test(script: str) -> bool:
    """`npm init` default: always exits 1, so it says nothing about the code."""
    return "no test specified" in script.lower()


_NODE_TEST_FILE = re.compile(r"\.(?:test|spec)\.(?:js|mjs|cjs)$")
_NODE_TEST_DIRS = ("tests", "test", "__tests__")


def find_node_test_files(workspace: Path) -> list[str]:
    """`*.test.js|mjs|cjs` / `*.spec.*` in tests/, test/, __tests__/ or the root (relative, sorted)."""
    ws = workspace.resolve()
    found: list[str] = []
    for f in ws.iterdir() if ws.is_dir() else []:
        if f.is_file() and _NODE_TEST_FILE.search(f.name):
            found.append(f.name)
    for d in _NODE_TEST_DIRS:
        base = ws / d
        if not base.is_dir():
            continue
        for root, dirs, files in os.walk(base):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x != "node_modules"]
            for name in files:
                if _NODE_TEST_FILE.search(name):
                    found.append((Path(root) / name).relative_to(ws).as_posix())
    return sorted(dict.fromkeys(found))


def _node_test_runner(workspace: Path) -> list[str] | None:
    if not (workspace / "package.json").is_file() or not shutil.which("node"):
        return None
    files = find_node_test_files(workspace)
    if not files:
        return None
    # Explicit files: newer Node reads a bare directory argument as a glob.
    return ["node", "--test", "--test-reporter=tap", *files]


def _has_pytest_project(workspace: Path) -> bool:
    if (workspace / "pytest.ini").is_file():
        return True
    if (workspace / "pyproject.toml").is_file():
        try:
            text = (workspace / "pyproject.toml").read_text(encoding="utf-8")
        except OSError:
            text = ""
        if "[tool.pytest" in text:
            return True
    return (workspace / "tests").is_dir() or (workspace / "test").is_dir()


def _has_python_test_file(ws: Path) -> bool:
    """The project's own tests only: installed packages ship test files too."""
    for _dir, dirs, files in os.walk(ws):
        dirs[:] = [
            d for d in dirs if not d.startswith(".") and d not in ("node_modules", "venv", "site-packages")
        ]
        if any(f.startswith("test_") and f.endswith(".py") for f in files):
            return True
    return False


def detect_test_runner(workspace: Path, rel: str = ".") -> TestRunnerSpec | None:
    ws = workspace.resolve()
    npm = _npm_runner(ws)
    if npm:
        argv, name = npm
        return TestRunnerSpec(runner=name, argv=argv, cwd=ws)
    node = _node_test_runner(ws)
    if node:
        return TestRunnerSpec(runner="node", argv=node, cwd=ws)
    if (ws / "go.mod").is_file() and shutil.which("go"):
        return TestRunnerSpec(runner="go", argv=["go", "test", "./..."], cwd=ws)
    if (ws / "Cargo.toml").is_file() and shutil.which("cargo"):
        return TestRunnerSpec(runner="cargo", argv=["cargo", "test"], cwd=ws)
    if _has_pytest_project(ws):
        py = resolve_project_python(ws)
        argv = _pytest_argv(py, rel)
        return TestRunnerSpec(runner="pytest", argv=argv, cwd=ws)
    tests_dir = ws / rel / "tests" if rel != "." else ws / "tests"
    if not tests_dir.is_dir() and (ws / "tests").is_dir():
        tests_dir = ws / "tests"
    if tests_dir.is_dir() or _has_python_test_file(ws):
        py = resolve_project_python(ws)
        discover = rel if rel != "." else "tests"
        argv = py + [
            "-m",
            "unittest",
            "discover",
            "-s",
            discover,
            "-p",
            "test_*.py",
            "-q",
        ]
        return TestRunnerSpec(runner="unittest", argv=argv, cwd=ws)
    return None


def _pytest_argv(py: list[str], target: str) -> list[str]:
    """No target for the whole project: naming "." would override the project's testpaths."""
    return py + [
        "-B",
        "-m",
        "pytest",
        *([target] if target not in ("", ".") else []),
        "-rA",
        "--tb=short",
        "-q",
    ]


def _apply_pytest_filter(argv: list[str], test_filter: str | None) -> list[str]:
    if not test_filter:
        return argv
    f = test_filter.strip()
    if not f:
        return argv
    out = list(argv)
    if "/" in f or f.endswith(".py"):
        out.append(f)
    else:
        out.extend(["-k", f])
    return out


_GO_TEST_FAIL = re.compile(r"^--- FAIL:\s+(\S+)", re.MULTILINE)
_CARGO_FAIL = re.compile(r"^test\s+(\S+)\s+\.\.\.\s+FAILED", re.MULTILINE)


def _parse_pytest_output(combined: str) -> tuple[list[str], list[str], list[str]]:
    failed = list(dict.fromkeys(_PYTEST_FAILED.findall(combined)))
    passed = list(
        dict.fromkeys(m.group(1) or m.group(2) for m in _PYTEST_PASSED_LINE.finditer(combined))
    )
    errors: list[str] = []
    for line in combined.splitlines():
        if line.startswith("ERROR ") or " ERROR at " in line:
            errors.append(line.strip()[:240])
    if not failed and " failed" in combined.lower():
        for m in re.finditer(r"^([^\s]+\.py::\S+)\s", combined, re.MULTILINE):
            tid = m.group(1)
            if tid not in failed:
                failed.append(tid)
    return passed, failed, errors[:20]


_TAP_RESULT = re.compile(r"^\s*(ok|not ok) \d+ - (.+?)\s*(?:#.*)?$", re.MULTILINE)


def _parse_node_tap_output(combined: str) -> tuple[list[str], list[str]]:
    passed: list[str] = []
    failed: list[str] = []
    for status, name in _TAP_RESULT.findall(combined):
        name = name.replace("\\\\", "/").replace("\\", "/")
        (failed if status == "not ok" else passed).append(name)
    return list(dict.fromkeys(passed)), list(dict.fromkeys(failed))


def _parse_go_test_output(combined: str) -> tuple[list[str], list[str]]:
    failed = list(dict.fromkeys(_GO_TEST_FAIL.findall(combined)))
    return [], failed


def _parse_cargo_test_output(combined: str) -> tuple[list[str], list[str]]:
    failed = list(dict.fromkeys(_CARGO_FAIL.findall(combined)))
    return [], failed


# "ERROR: test_x (mod.Class)" under a ===== line, or "____ test_x ____" from pytest.
_FAILURE_HEAD = re.compile(r"^(?:={20,}\n(?=(?:FAIL|ERROR): )|_{3,} .+ _{3,}$)", re.MULTILINE)
_SECTION_END = re.compile(r"^(?:-{60,}\nRan \d+ test|=+ .+ =+$)", re.MULTILINE)


# pytest -rA repeats what passing tests printed.
_PYTEST_PASSES = re.compile(r"^=+ PASSES =+\n.*?(?=^=+ )", re.MULTILINE | re.DOTALL)


def _clip_middle(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = limit // 3
    return text[:head].rstrip() + "\n…\n" + text[-(limit - head) :].lstrip()


def focus_output(output: str, *, success: bool) -> str:
    """What the model needs: the result line, or the first failures in full.

    Reading is slow on a local model: 4000 characters take about a minute on a small GPU.
    """
    text = _PYTEST_PASSES.sub("", output).strip()
    if success:
        return "\n".join(text.splitlines()[-3:])[-300:]
    heads = [m.start() for m in _FAILURE_HEAD.finditer(text)]
    if not heads:
        return _clip_middle(text, OUTPUT_MAX)
    parts: list[str] = []
    for i, start in enumerate(heads[:3]):
        stop = heads[i + 1] if i + 1 < len(heads) else len(text)
        end = _SECTION_END.search(text, text.index("\n", start) + 1, stop)
        parts.append(_clip_middle(text[start : end.start() if end else stop].strip(), 1100))
    if len(heads) > 3:
        parts.append(f"… {len(heads) - 3} more failure(s) not shown")
    parts.append("\n".join(text.splitlines()[-2:])[-300:])
    return "\n\n".join(parts)


def run_detected_tests(
    workspace: Path,
    *,
    path: str = ".",
    test_filter: str | None = None,
    timeout_sec: int = 180,
) -> TestRunOutcome:
    spec = detect_test_runner(workspace, rel=path if path != "." else ".")
    if spec is None:
        return TestRunOutcome(
            success=False,
            runner="none",
            command="",
            exit_code=-1,
            skipped=True,
            skip_reason="No test runner detected for this project.",
        )
    argv = list(spec.argv)
    if spec.runner == "pytest":
        py = resolve_project_python(workspace)
        target = path if path and path != "." else "."
        argv = _apply_pytest_filter(_pytest_argv(py, target), test_filter)
    elif spec.runner == "node" and test_filter and test_filter.strip():
        # A filter names test files from the detected list (substring match).
        wanted = test_filter.strip().replace("\\", "/")
        picked = [f for f in argv[3:] if wanted in f]
        if picked:
            argv = argv[:3] + picked
    cmd_display = " ".join(argv)
    timeout = max(30, min(int(timeout_sec), 600))
    cwd = spec.cwd or workspace.resolve()
    # Windows: npm/pnpm/yarn are .cmd shims; CreateProcess needs the resolved path.
    resolved = shutil.which(argv[0])
    if resolved:
        argv[0] = resolved
    try:
        completed = subprocess.run(
            argv,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return TestRunOutcome(
            success=False,
            runner=spec.runner,
            command=cmd_display,
            exit_code=-1,
            errors=[
                f"Tests timed out after {timeout}s. Run only the tests for your change: "
                "pass filter (a test file), or a larger timeout_sec."
            ],
            output_tail="",
        )
    except OSError as exc:
        return TestRunOutcome(
            success=False,
            runner=spec.runner,
            command=cmd_display,
            exit_code=-1,
            skipped=True,
            skip_reason=f"Could not start test runner: {exc}",
        )
    stdout = completed.stdout or ""
    stderr = completed.stderr or ""
    combined = stdout + "\n" + stderr
    tail = focus_output(combined, success=completed.returncode == 0)
    passed: list[str] = []
    failed: list[str] = []
    errors: list[str] = []
    if spec.runner == "pytest":
        passed, failed, errors = _parse_pytest_output(combined)
    elif spec.runner == "node":
        passed, failed = _parse_node_tap_output(combined)
    elif spec.runner == "go":
        passed, failed = _parse_go_test_output(combined)
    elif spec.runner == "cargo":
        passed, failed = _parse_cargo_test_output(combined)
    ok = completed.returncode == 0
    if not ok and not failed and spec.runner != "pytest":
        errors.append(f"exit {completed.returncode}")
    return TestRunOutcome(
        success=ok,
        runner=spec.runner,
        command=cmd_display,
        exit_code=completed.returncode,
        passed_ids=passed,
        failed_ids=failed,
        errors=errors,
        output_tail=tail,
    )


def detected_test_command(workspace: Path) -> str:
    spec = detect_test_runner(workspace)
    if spec is None:
        return ""
    return " ".join(spec.argv)


def test_run_consent_signature(workspace: Path) -> str:
    """Fingerprint of what the detected test run actually executes (not argv alone)."""
    ws = workspace.resolve()
    parts: list[str] = []
    pkg = ws / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            script = (data.get("scripts") or {}).get("test")
            if isinstance(script, str) and script.strip():
                parts.append(f"npm_scripts_test:{script.strip()}")
        except (OSError, json.JSONDecodeError):
            pass
    spec = detect_test_runner(ws)
    if spec is not None:
        parts.append("runner:" + spec.runner)
        parts.append("argv:" + " ".join(spec.argv))
    parts.append("py:" + "|".join(resolve_project_python(ws)))
    body = "\n".join(parts)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:32]


def test_baseline_cache_key(workspace: Path) -> str:
    from core.test_baseline_cache_key import test_baseline_cache_key as _key

    return _key(workspace)


def _local_bin(workspace: Path, name: str) -> Path | None:
    base = workspace / "node_modules" / ".bin"
    if sys.platform == "win32":
        for candidate in (base / f"{name}.cmd", base / f"{name}.exe", base / name):
            if candidate.is_file():
                return candidate
        return None
    path = base / name
    return path if path.is_file() else None


def build_tsc_command(workspace: Path) -> list[str] | None:
    if not (workspace / "tsconfig.json").is_file():
        return None
    local = _local_bin(workspace, "tsc")
    if local is not None:
        return [str(local), "--noEmit"]
    if shutil.which("tsc"):
        return ["tsc", "--noEmit"]
    return None


def build_edit_check_command(
    workspace: Path,
    *,
    kind: str,
    path: str = "",
) -> tuple[list[str], str] | None:
    """Return argv for an EDIT-permission check (predetermined, not freeform shell)."""
    ws = workspace.resolve()
    k = (kind or "").strip().lower()
    if k in ("test", "tests", "project_tests"):
        spec = detect_test_runner(ws)
        if not spec:
            return None
        return (spec.argv, spec.runner)
    if k == "tsc":
        cmd = build_tsc_command(ws)
        return (cmd, "tsc") if cmd else None
    if k == "python_file":
        rel = path.strip()
        if not rel.endswith(".py"):
            return None
        py = resolve_project_python(ws)
        return (py + [rel], "python")
    if k == "node_file":
        rel = path.strip()
        if not rel.endswith((".js", ".mjs", ".cjs")):
            return None
        node = shutil.which("node") or "node"
        return ([node, rel], "node")
    if k == "eslint":
        if not path.strip():
            return None
        local = _local_bin(ws, "eslint")
        if local is not None:
            return ([str(local), path.strip()], "eslint")
        if shutil.which("eslint"):
            return (["eslint", path.strip()], "eslint")
    return None


def run_argv_command(
    workspace: Path,
    argv: list[str],
    *,
    runner: str,
    timeout_sec: int = 180,
) -> TestRunOutcome:
    timeout = max(30, min(int(timeout_sec), 600))
    cmd_display = " ".join(argv)
    try:
        completed = subprocess.run(
            argv,
            cwd=workspace.resolve(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return TestRunOutcome(
            success=False,
            runner=runner,
            command=cmd_display,
            exit_code=-1,
            errors=[f"Command timed out after {timeout}s"],
        )
    combined = (completed.stdout or "") + "\n" + (completed.stderr or "")
    # A script's own output can be the answer, so keep it on success too.
    tail = (
        _clip_middle(combined.strip(), OUTPUT_MAX)
        if completed.returncode == 0
        else focus_output(combined, success=False)
    )
    return TestRunOutcome(
        success=completed.returncode == 0,
        runner=runner,
        command=cmd_display,
        exit_code=completed.returncode,
        output_tail=tail,
        errors=[] if completed.returncode == 0 else [f"exit {completed.returncode}"],
    )


def outcome_to_tool_dict(out: TestRunOutcome) -> dict:
    """Result for the model. Names of passing tests are only counted: hundreds of them cost minutes."""
    return {
        "success": out.success,
        "runner": out.runner,
        "command": out.command,
        "exit_code": out.exit_code,
        "passed": len(out.passed_ids),
        "failed": out.failed_ids[:_MAX_FAILED_IDS],
        "failed_count": len(out.failed_ids),
        "errors": out.errors,
        "output_tail": out.output_tail,
        "skipped": out.skipped,
        "skip_reason": out.skip_reason,
        "error": None
        if out.success
        else (
            out.skip_reason
            or (out.errors[0] if out.errors else f"Command failed (exit {out.exit_code})")
        ),
    }