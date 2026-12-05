# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Detect workspace kind so trust gates match static sites vs Node frameworks vs Python."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from pathlib import Path


class ProjectKind(str, Enum):
    STATIC_WEB = "static-web"
    NODE_APP = "node-app"
    PYTHON = "python"
    UNKNOWN = "unknown"


_NODE_CONFIG = (
    "vite.config.ts",
    "vite.config.js",
    "vite.config.mjs",
    "next.config.js",
    "next.config.mjs",
    "next.config.ts",
    "nuxt.config.ts",
    "nuxt.config.js",
    "angular.json",
    "svelte.config.js",
)


@dataclass(frozen=True)
class ProjectProfile:
    kind: ProjectKind
    has_root_index: bool
    reasons: tuple[str, ...] = ()

    @property
    def static_http_smoke(self) -> bool:
        """Builtin Playwright smoke via workspace http.server (not npm run dev)."""
        if self.kind == ProjectKind.STATIC_WEB and self.has_root_index:
            return True
        if self.kind == ProjectKind.NODE_APP and self.has_root_index:
            return True
        if self.kind == ProjectKind.UNKNOWN and self.has_root_index:
            return True
        return False

    @property
    def strict_index_delivery(self) -> bool:
        """Delivery gate may require index.html for generic 'page/component' tasks."""
        return self.kind in (ProjectKind.STATIC_WEB, ProjectKind.UNKNOWN) and self.has_root_index

    @property
    def smoke_theme_toggle(self) -> bool:
        return self.kind == ProjectKind.STATIC_WEB and self.has_root_index


def _has_root_index(ws: Path) -> bool:
    return (ws / "index.html").is_file() or (ws / "Index.html").is_file()


def _read_package_json(ws: Path) -> dict | None:
    pkg = ws / "package.json"
    if not pkg.is_file():
        return None
    try:
        return json.loads(pkg.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None


def detect_project_profile(workspace: Path) -> ProjectProfile:
    ws = workspace.resolve()
    reasons: list[str] = []
    has_index = _has_root_index(ws)

    if any((ws / name).is_file() for name in _NODE_CONFIG):
        reasons.append("node framework config")
        return ProjectProfile(ProjectKind.NODE_APP, has_index, tuple(reasons))

    pkg = _read_package_json(ws)
    if pkg:
        deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
        dep_keys = " ".join(deps).lower()
        if any(k in dep_keys for k in ("vite", "next", "nuxt", "react-scripts", "@remix-run")):
            reasons.append("package.json framework deps")
            return ProjectProfile(ProjectKind.NODE_APP, has_index, tuple(reasons))
        if has_index and not any(
            (ws / f).is_file() for f in _NODE_CONFIG
        ):
            scripts = pkg.get("scripts") or {}
            if isinstance(scripts, dict) and scripts.get("dev") and not has_index:
                reasons.append("package.json dev script without root index")
                return ProjectProfile(ProjectKind.NODE_APP, False, tuple(reasons))

    if (ws / "pyproject.toml").is_file() or (ws / "requirements.txt").is_file():
        if not pkg and not has_index:
            reasons.append("python manifest")
            return ProjectProfile(ProjectKind.PYTHON, has_index, tuple(reasons))

    if has_index:
        reasons.append("root index.html")
        return ProjectProfile(ProjectKind.STATIC_WEB, True, tuple(reasons))

    return ProjectProfile(ProjectKind.UNKNOWN, False, tuple(reasons))


@lru_cache(maxsize=64)
def cached_project_profile(workspace_key: str) -> ProjectProfile:
    return detect_project_profile(Path(workspace_key))


def get_project_profile(workspace: Path) -> ProjectProfile:
    return cached_project_profile(str(workspace.resolve()))


def delivery_requires_index_html(
    workspace: Path, *, requires_entry: bool, user_text: str = ""
) -> bool:
    """Whether delivery gate should enforce index.html for this workspace + intent."""
    if not requires_entry:
        return False
    from core.turn_integrity import html_paths_referenced_in_user_message

    named = html_paths_referenced_in_user_message(user_text)
    if any(Path(p).name.lower() == "index.html" for p in named):
        return True
    prof = get_project_profile(workspace)
    return prof.strict_index_delivery