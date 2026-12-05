# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
"""Decide whether test regressions plausibly come from paths the agent edited."""

from __future__ import annotations

import ast
import re
from pathlib import Path

_EXIT_CODE_REGRESSION = "__exit_code_regression__"

_JS_IMPORT = re.compile(
    r"""(?:import\s+[^'"]+from\s+|import\s+)['"](\.[^'"]+)['"]"""
    r"""|require\s*\(\s*['"](\.[^'"]+)['"]\s*\)"""
)


def _posix_rel(path: Path, workspace: Path) -> str:
    try:
        return path.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return path.as_posix().replace("\\", "/")


def _norm_path_str(raw: str) -> str:
    return raw.replace("\\", "/").lstrip("./")


def _norm_touched(workspace: Path, touched_paths: set[str]) -> set[str]:
    ws = workspace.resolve()
    out: set[str] = set()
    for raw in touched_paths:
        p = _norm_path_str(raw)
        if not p:
            continue
        candidate = (ws / p).resolve()
        if candidate.is_file():
            out.add(_posix_rel(candidate, ws))
        out.add(p)
    return out


def pytest_node_test_file(test_id: str) -> str:
    tid = test_id.strip()
    if "::" in tid:
        return _norm_path_str(tid.split("::", 1)[0])
    return _norm_path_str(tid)


def _module_candidates(
    workspace: Path,
    module: str,
    *,
    search_from: Path | None = None,
) -> list[Path]:
    if not module or module.startswith("."):
        return []
    parts = module.split(".")
    found: list[Path] = []
    roots = [workspace.resolve()]
    if search_from is not None:
        roots.insert(0, search_from.resolve())
    seen: set[Path] = set()
    for root in roots:
        base = root.joinpath(*parts)
        for candidate in (base.with_suffix(".py"), base / "__init__.py"):
            if candidate.is_file() and candidate not in seen:
                seen.add(candidate)
                found.append(candidate)
    return found


def _resolve_import_from(
    workspace: Path,
    test_file: Path,
    node: ast.ImportFrom,
) -> set[str]:
    paths: set[str] = set()
    base = test_file.parent
    level = node.level or 0
    for _ in range(level):
        base = base.parent
    module = node.module or ""
    if module:
        for path in _module_candidates(workspace, module, search_from=test_file.parent):
            paths.add(_posix_rel(path, workspace))
    for alias in node.names:
        if alias.name == "*":
            continue
        if level > 0:
            if module:
                sub = base / module.replace(".", "/")
                for candidate in (sub.with_suffix(".py"), sub / "__init__.py"):
                    if candidate.is_file():
                        paths.add(_posix_rel(candidate, workspace))
            else:
                mod_path = base / f"{alias.name}.py"
                if mod_path.is_file():
                    paths.add(_posix_rel(mod_path, workspace))
                init_path = base / alias.name / "__init__.py"
                if init_path.is_file():
                    paths.add(_posix_rel(init_path, workspace))
        else:
            name = f"{module}.{alias.name}" if module else alias.name
            for path in _module_candidates(workspace, name, search_from=test_file.parent):
                paths.add(_posix_rel(path, workspace))
    return paths


def _python_related_paths(workspace: Path, test_rel: str) -> set[str]:
    ws = workspace.resolve()
    rel = _norm_path_str(test_rel)
    test_path = ws / rel
    paths: set[str] = {rel}
    if not test_path.is_file():
        return paths
    parent = test_path.parent
    while True:
        try:
            parent.relative_to(ws)
        except ValueError:
            break
        conftest = parent / "conftest.py"
        if conftest.is_file():
            paths.add(_posix_rel(conftest, ws))
        if parent == ws:
            break
        parent = parent.parent
    try:
        tree = ast.parse(test_path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return paths
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                for path in _module_candidates(ws, alias.name, search_from=test_path.parent):
                    paths.add(_posix_rel(path, ws))
        elif isinstance(node, ast.ImportFrom):
            paths |= _resolve_import_from(ws, test_path, node)
    return paths


def _js_related_paths(workspace: Path, test_rel: str) -> set[str]:
    ws = workspace.resolve()
    rel = _norm_path_str(test_rel)
    test_path = ws / rel
    paths: set[str] = {rel}
    if not test_path.is_file():
        return paths
    try:
        text = test_path.read_text(encoding="utf-8")
    except OSError:
        return paths
    for match in _JS_IMPORT.finditer(text):
        rel_import = match.group(1) or match.group(2)
        if not rel_import:
            continue
        resolved = (test_path.parent / rel_import).resolve()
        for suffix in ("", ".js", ".ts", ".mjs", ".cjs", "/index.js", "/index.ts"):
            candidate = Path(str(resolved) + suffix) if suffix.startswith("/") else Path(str(resolved) + suffix)
            if candidate.is_file():
                paths.add(_posix_rel(candidate, ws))
                break
    return paths


def related_paths_for_test(workspace: Path, test_id: str) -> set[str]:
    rel = pytest_node_test_file(test_id)
    if rel.endswith((".py", ".pyi")):
        return _python_related_paths(workspace, rel)
    if rel.endswith((".js", ".mjs", ".cjs", ".ts", ".tsx")):
        return _js_related_paths(workspace, rel)
    return {rel}


def regressions_attributable_to_touched(
    workspace: Path,
    regressed: list[str],
    touched_paths: set[str],
) -> bool:
    """True if at least one regressed test ties to a path the agent touched."""
    touched = _norm_touched(workspace, touched_paths)
    if not touched:
        return False
    tests = [r for r in regressed if r != _EXIT_CODE_REGRESSION]
    if not tests:
        return any(
            p.startswith("tests/")
            or p.endswith("_test.py")
            or "/tests/" in f"/{p}/"
            for p in touched
        )
    for tid in tests:
        related = related_paths_for_test(workspace, tid)
        if not related:
            return True
        if touched.intersection(related):
            return True
    return False