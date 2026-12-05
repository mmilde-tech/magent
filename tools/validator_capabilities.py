# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def _subprocess_kwargs() -> dict:
    kw: dict = {"capture_output": True, "text": True, "timeout": 20}
    if sys.platform == "win32":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return kw


def _probe(argv: list[str]) -> bool:
    try:
        completed = subprocess.run(argv, **_subprocess_kwargs())
        return completed.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return False


@dataclass(frozen=True)
class ToolchainCapabilities:
    node: str | None
    tsc: str | None
    esbuild: str | None
    npx_tsc: bool
    npx_esbuild: bool
    eslint: str | None
    npx_eslint: bool

    def summary_lines(self) -> list[str]:
        lines = [
            f"Node.js: {self.node or 'not found'}",
            f"tsc: {self.tsc or ('npx (cached)' if self.npx_tsc else 'not found')}",
            f"esbuild: {self.esbuild or ('npx (cached)' if self.npx_esbuild else 'not found')}",
            f"eslint: {self.eslint or ('npx (cached)' if self.npx_eslint else 'not found')}",
        ]
        return lines


@lru_cache(maxsize=1)
def get_toolchain_capabilities() -> ToolchainCapabilities:
    node = shutil.which("node")
    tsc = shutil.which("tsc")
    esbuild = shutil.which("esbuild")
    eslint = shutil.which("eslint")
    npx_tsc = False
    npx_esbuild = False
    npx_eslint = False
    if node and not tsc:
        npx_tsc = _probe(["npx", "--no-install", "tsc", "--version"])
        if not npx_tsc:
            npx_tsc = _probe(["npx", "tsc", "--version"])
    if node and not esbuild:
        npx_esbuild = _probe(["npx", "--no-install", "esbuild", "--version"])
        if not npx_esbuild:
            npx_esbuild = _probe(["npx", "esbuild", "--version"])
    if node and not eslint:
        npx_eslint = _probe(["npx", "--no-install", "eslint", "--version"])
        if not npx_eslint:
            npx_eslint = _probe(["npx", "eslint", "--version"])
    return ToolchainCapabilities(
        node=node,
        tsc=tsc,
        esbuild=esbuild,
        npx_tsc=npx_tsc,
        npx_esbuild=npx_esbuild,
        eslint=eslint,
        npx_eslint=npx_eslint,
    )


def resolve_project_tsc(workspace: Path) -> list[str] | None:
    caps = get_toolchain_capabilities()
    if not caps.node:
        return None
    win = sys.platform == "win32"
    for root in (workspace.resolve(),):
        local = root / "node_modules" / ".bin" / ("tsc.cmd" if win else "tsc")
        if local.is_file():
            return [str(local)]
    if caps.tsc:
        return [caps.tsc]
    if caps.npx_tsc:
        return ["npx", "--no-install", "tsc"]
    return None


def resolve_esbuild_argv() -> list[str] | None:
    caps = get_toolchain_capabilities()
    if caps.esbuild:
        return [caps.esbuild]
    if caps.node and caps.npx_esbuild:
        return ["npx", "--no-install", "esbuild"]
    return None


_ESLINT_CONFIG_NAMES = (
    "eslint.config.js",
    "eslint.config.mjs",
    "eslint.config.cjs",
    ".eslintrc",
    ".eslintrc.json",
    ".eslintrc.js",
    ".eslintrc.cjs",
    ".eslintrc.yaml",
    ".eslintrc.yml",
)


def workspace_has_eslint_config(workspace: Path) -> bool:
    root = workspace.resolve()
    for name in _ESLINT_CONFIG_NAMES:
        if (root / name).is_file():
            return True
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("eslintConfig"):
                return True
        except (OSError, json.JSONDecodeError):
            pass
    return False


def resolve_project_eslint(workspace: Path) -> list[str] | None:
    caps = get_toolchain_capabilities()
    if not caps.node:
        return None
    win = sys.platform == "win32"
    local = workspace.resolve() / "node_modules" / ".bin" / ("eslint.cmd" if win else "eslint")
    if local.is_file():
        return [str(local)]
    if caps.eslint:
        return [caps.eslint]
    if caps.npx_eslint:
        return ["npx", "--no-install", "eslint"]
    return None


def find_tsconfig(workspace: Path, file_path: Path) -> Path | None:
    root = workspace.resolve()
    cur = file_path.parent.resolve()
    while True:
        candidate = cur / "tsconfig.json"
        if candidate.is_file():
            return candidate
        if cur == root:
            break
        parent = cur.parent
        if parent == cur or not str(cur).startswith(str(root)):
            break
        cur = parent
    root_cfg = root / "tsconfig.json"
    return root_cfg if root_cfg.is_file() else None
