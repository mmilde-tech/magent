# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Locate fixture roots and mAgent install for edit-repair evals."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


def magent_install_root() -> Path:
    """mAgent package root (contains scripts/run_edit_evals.py)."""
    return Path(__file__).resolve().parents[3]


def is_magent_source_workspace(workspace: Path) -> bool:
    w = workspace.resolve()
    return (w / "scripts" / "run_edit_evals.py").is_file()


def fixture_roots_for_workspace(workspace: Path) -> list[Path]:
    """Project-local fixture directories (may be empty)."""
    w = workspace.resolve()
    roots: list[Path] = []
    for rel in (
        w / "evals" / "edit_repair" / "fixtures",
        w / "magent" / "evals" / "edit_repair" / "fixtures",
        w / ".local-agent" / "edit_repair" / "fixtures",
    ):
        if rel.is_dir():
            roots.append(rel)
    return roots


def bundled_fixture_root() -> Path:
    return Path(__file__).resolve().parent / "fixtures"


@dataclass
class EditEvalScope:
    workspace: Path
    install_root: Path
    fixture_roots: list[Path]
    include_bundled_fixtures: bool


def resolve_edit_eval_scope(
    workspace: Path,
    *,
    include_bundled: bool | None = None,
) -> EditEvalScope:
    w = workspace.resolve()
    roots = fixture_roots_for_workspace(w)
    bundled = include_bundled if include_bundled is not None else is_magent_source_workspace(w)
    if bundled:
        br = bundled_fixture_root()
        if br.is_dir() and br not in roots:
            roots.append(br)
    return EditEvalScope(
        workspace=w,
        install_root=magent_install_root(),
        fixture_roots=roots,
        include_bundled_fixtures=bundled,
    )


def list_all_fixtures(scope: EditEvalScope) -> list[Path]:
    out: list[Path] = []
    seen: set[str] = set()
    for root in scope.fixture_roots:
        if not root.is_dir():
            continue
        for p in sorted(root.iterdir()):
            if not p.is_dir() or not (p / "task.txt").is_file():
                continue
            key = p.name
            if key in seen:
                continue
            seen.add(key)
            out.append(p)
    return out