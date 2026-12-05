# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field


@dataclass
class PackageInstallRequest:
    manager: str
    packages: list[str] = field(default_factory=list)
    from_requirements: str | None = None
    dev_dependency: bool = False
    global_install: bool = False
    raw_command: str = ""

    @property
    def is_install(self) -> bool:
        return bool(self.packages or self.from_requirements)


def parse_install_command(command: str) -> PackageInstallRequest | None:
    command = command.strip()
    if not command:
        return None
    lower = command.lower()

    manager = ""
    if re.search(r"(^|\s)(pip3?|python\s+-m\s+pip)(\s|$)", lower):
        manager = "pip"
    elif re.search(r"\bnpm\b", lower):
        manager = "npm"
    elif re.search(r"\byarn\b", lower):
        manager = "yarn"
    elif re.search(r"\bpnpm\b", lower):
        manager = "pnpm"
    elif re.search(r"\buv\s+pip\s+install\b", lower):
        manager = "uv"
    elif re.search(r"\bpoetry\s+add\b", lower):
        manager = "poetry"
    else:
        return None

    if manager == "pip" and " install" not in lower and " -m pip" not in lower:
        return None
    if manager == "npm" and not re.search(r"\bnpm\s+(install|i)\b", lower):
        if not re.search(r"\bnpm\s+ci\b", lower):
            return None
    if manager == "yarn" and " add" not in lower and " install" not in lower:
        return None
    if manager == "pnpm" and " add" not in lower and " install" not in lower:
        return None

    try:
        tokens = shlex.split(command, posix=False)
    except ValueError:
        tokens = command.split()

    req = PackageInstallRequest(manager=manager, raw_command=command)
    tok_lower = [t.lower() for t in tokens]

    if "-g" in tok_lower or "--global" in tok_lower or "--user" in tok_lower:
        req.global_install = True
    if (
        "--save-dev" in tok_lower
        or "-D" in tokens
        or "--dev" in tok_lower
        or (manager == "yarn" and "-D" in tokens)
    ):
        req.dev_dependency = True

    for i, t in enumerate(tok_lower):
        if t in ("-r", "--requirement") and i + 1 < len(tokens):
            req.from_requirements = tokens[i + 1]
            break
        if t == "requirements.txt" and "install" in " ".join(tok_lower):
            req.from_requirements = tokens[i]
            break

    skip = {
        "pip",
        "pip3",
        "python",
        "-m",
        "npm",
        "npx",
        "yarn",
        "pnpm",
        "uv",
        "poetry",
        "install",
        "i",
        "add",
        "ci",
        "-r",
        "--requirement",
        "--save-dev",
        "--save",
        "-D",
        "-g",
        "--global",
        "--user",
        "--dev",
        "run",
    }
    for t in tokens:
        tl = t.lower()
        if tl in skip:
            continue
        if t.startswith("-"):
            continue
        if t.endswith((".txt", ".lock")) and "requirements" in t.lower():
            if not req.from_requirements:
                req.from_requirements = t
            continue
        if manager == "poetry" and tl in ("add", "install"):
            continue
        req.packages.append(t)

    if req.from_requirements or req.packages or "install" in lower or " add" in lower or " ci" in lower:
        return req
    return None


def format_package_install_prompt(req: PackageInstallRequest) -> str:
    lines = [
        "PACKAGE INSTALL REQUEST",
        "────────────────────────",
        f"Manager:   {req.manager}",
        f"Command:   {req.raw_command}",
    ]
    if req.global_install:
        lines.append("Scope:     GLOBAL / user site (extra caution)")
    else:
        lines.append("Scope:     project / local")
    if req.dev_dependency:
        lines.append("Type:      development dependencies")
    if req.from_requirements:
        lines.append(f"From file: {req.from_requirements}")
    if req.packages:
        lines.append("Packages:")
        for p in req.packages:
            lines.append(f"  • {p}")
    elif not req.from_requirements:
        lines.append("Packages:  (all deps from lockfile / package.json — review command)")
    lines.append("")
    lines.append("Only approve if you trust this project and the package names.")
    return "\n".join(lines)
