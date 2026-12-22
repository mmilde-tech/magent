# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from magent.memory.project_memory import FILES, ensure_project_memory, project_memory_root

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".local-agent", "dist", "build", ".next"}
MAX_README = 4000
MAX_MANIFEST = 8000


def _count_extensions(workspace: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    for dirpath, dirnames, filenames in os.walk(workspace):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            ext = Path(name).suffix.lower() or "(no ext)"
            counts[ext] = counts.get(ext, 0) + 1
    return dict(sorted(counts.items(), key=lambda x: -x[1])[:25])


def _top_level(workspace: Path) -> list[str]:
    items: list[str] = []
    try:
        for p in sorted(workspace.iterdir(), key=lambda x: x.name.lower()):
            if p.name in SKIP_DIRS:
                continue
            suffix = "/" if p.is_dir() else ""
            items.append(f"{p.name}{suffix}")
    except OSError:
        pass
    return items


def _read_snippet(path: Path, limit: int) -> str:
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def _git_summary(workspace: Path) -> dict[str, str]:
    try:
        branch = subprocess.run(
            ["git", "-C", str(workspace), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        remote = subprocess.run(
            ["git", "-C", str(workspace), "remote", "-v"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if branch.returncode != 0:
        return {}
    out = {"branch": (branch.stdout or "").strip()}
    if remote.returncode == 0 and remote.stdout:
        out["remotes"] = remote.stdout.strip()[:500]
    return out


def collect_project_facts(workspace: Path) -> dict[str, Any]:
    ws = workspace.resolve()
    facts: dict[str, Any] = {
        "workspace": str(ws),
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "top_level": _top_level(ws),
        "extension_counts": _count_extensions(ws),
        "git": _git_summary(ws),
        "manifests": {},
        "entry_hints": [],
    }

    checks = [
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "requirements.txt",
        "pyproject.toml",
        "Pipfile",
        "setup.py",
        "Cargo.toml",
        "go.mod",
        "composer.json",
        "README.md",
        "readme.md",
        "index.html",
        "main.py",
        "app.py",
        "manage.py",
        "vite.config.ts",
        "vite.config.js",
        "tsconfig.json",
    ]
    for name in checks:
        fp = ws / name
        if fp.is_file():
            facts["manifests"][name] = _read_snippet(fp, MAX_MANIFEST if name.endswith((".json", ".toml", ".txt")) else 2000)
            if name in ("main.py", "app.py", "index.html", "manage.py"):
                facts["entry_hints"].append(name)

    for sub in ("src", "app", "lib", "pages", "components"):
        if (ws / sub).is_dir():
            facts["entry_hints"].append(f"{sub}/")

    readme = ws / "README.md"
    if not readme.is_file():
        readme = ws / "readme.md"
    facts["readme_excerpt"] = _read_snippet(readme, MAX_README)
    return facts


def _heuristic_overview(facts: dict[str, Any]) -> str:
    manifests = list(facts.get("manifests", {}))
    exts = facts.get("extension_counts", {})
    top = facts.get("top_level", [])
    git = facts.get("git", {})
    purpose = "Unknown — see README excerpt."
    readme = facts.get("readme_excerpt", "")
    if readme:
        first_para = readme.split("\n\n")[0].replace("#", "").strip()[:400]
        if first_para:
            purpose = first_para

    tech: list[str] = []
    if "package.json" in manifests:
        tech.append("Node.js / JavaScript")
    if any(x in manifests for x in ("requirements.txt", "pyproject.toml", "Pipfile", "setup.py")):
        tech.append("Python")
    if ".tsx" in exts or ".ts" in exts:
        tech.append("TypeScript")
    if ".vue" in exts:
        tech.append("Vue")
    if "Cargo.toml" in manifests:
        tech.append("Rust")

    lines = [
        "# Overview",
        "",
        f"**Scanned:** {facts.get('scanned_at', '')}",
        "",
        "## Purpose",
        purpose,
        "",
        "## Technologies",
        ", ".join(tech) if tech else "_(detect from file types below)_",
        "",
        "## Top-level layout",
        "```",
        "\n".join(top[:40]),
        "```",
        "",
        "## Git",
        f"Branch: {git.get('branch', 'n/a')}" if git else "_Not a git repo or git unavailable._",
    ]
    if git.get("remotes"):
        lines.extend(["", "```", git["remotes"], "```"])
    return "\n".join(lines) + "\n"


def _heuristic_dependencies(facts: dict[str, Any]) -> str:
    manifests = facts.get("manifests", {})
    parts = ["# Dependencies", ""]
    if "package.json" in manifests:
        parts.append("## package.json\n```json\n" + manifests["package.json"][:MAX_MANIFEST] + "\n```\n")
    for name in ("requirements.txt", "pyproject.toml", "Pipfile"):
        if name in manifests:
            parts.append(f"## {name}\n```\n{manifests[name]}\n```\n")
    if len(parts) == 2:
        parts.append("_(No standard manifest files found.)_")
    return "\n".join(parts) + "\n"


def _heuristic_architecture(facts: dict[str, Any]) -> str:
    entries = facts.get("entry_hints", [])
    exts = facts.get("extension_counts", {})
    dominant = ", ".join(f"{k} ({v})" for k, v in list(exts.items())[:8])
    return (
        "# Architecture\n\n"
        "## Likely entry points\n"
        + "\n".join(f"- `{e}`" for e in entries)
        + "\n\n## File mix\n"
        + dominant
        + "\n\n## Notes\n"
        "_Refine this section after reading key source files._\n"
    )


def _heuristic_conventions(facts: dict[str, Any]) -> str:
    exts = facts.get("extension_counts", {})
    notes = []
    if exts.get(".py", 0) > 5:
        notes.append("- Python project — prefer `pyproject.toml` / PEP 8 if present.")
    if exts.get(".ts", 0) + exts.get(".tsx", 0) > 5:
        notes.append("- TypeScript — check `tsconfig.json` for strictness.")
    if exts.get(".js", 0) > 10:
        notes.append("- JavaScript — check for ESLint/Prettier config at root.")
    body = "\n".join(notes) if notes else "- _(No strong conventions detected yet.)_"
    return f"# Coding conventions\n\n{body}\n"


def _heuristic_decisions(facts: dict[str, Any]) -> str:
    return (
        "# Important decisions\n\n"
        f"- Auto-analysis ran at {facts.get('scanned_at', '')}.\n"
        "- Memory may be stale; always prefer live source code.\n"
    )


def write_heuristic_memory(workspace: Path, facts: dict[str, Any] | None = None) -> Path:
    ensure_project_memory(workspace)
    root = project_memory_root(workspace)
    facts = facts or collect_project_facts(workspace)
    writers = {
        "overview.md": _heuristic_overview,
        "architecture.md": _heuristic_architecture,
        "conventions.md": _heuristic_conventions,
        "dependencies.md": _heuristic_dependencies,
        "decisions.md": _heuristic_decisions,
    }
    for name, fn in writers.items():
        (root / name).write_text(fn(facts), encoding="utf-8")
    index = {
        "scanned_at": facts.get("scanned_at"),
        "top_level_count": len(facts.get("top_level", [])),
        "manifests": list(facts.get("manifests", {})),
    }
    (root.parent / "project_index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    return root


def _llm_refine_memory(workspace: Path, model_id: str, facts: dict[str, Any]) -> bool:
    from magent.core.openai_client import create_lm_studio_client

    client = create_lm_studio_client()
    payload = json.dumps(
        {
            "top_level": facts.get("top_level"),
            "extension_counts": facts.get("extension_counts"),
            "entry_hints": facts.get("entry_hints"),
            "readme_excerpt": facts.get("readme_excerpt", "")[:2500],
            "manifest_names": list(facts.get("manifests", {})),
            "package_json": facts.get("manifests", {}).get("package.json", "")[:3000],
            "requirements": facts.get("manifests", {}).get("requirements.txt", "")[:2000],
        },
        ensure_ascii=False,
    )
    system = (
        "You analyze a software project for a local coding agent's memory bank. "
        "Reply with ONLY valid JSON (no markdown fence) with keys: "
        "overview, architecture, conventions, dependencies, decisions. "
        "Each value is markdown body WITHOUT a top-level H1 title (titles are added separately). "
        "Be factual; use 'unknown' where unsure."
    )
    try:
        resp = client.chat.completions.create(
            model=model_id,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": f"Project facts:\n{payload}"},
            ],
            temperature=0.2,
            max_tokens=4096,
        )
        raw = (resp.choices[0].message.content or "").strip()
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        data = json.loads(raw)
    except Exception:
        return False

    root = project_memory_root(workspace)
    titles = {
        "overview": "Overview",
        "architecture": "Architecture",
        "conventions": "Coding conventions",
        "dependencies": "Dependencies",
        "decisions": "Important decisions",
    }
    mapping = {
        "overview": "overview.md",
        "architecture": "architecture.md",
        "conventions": "conventions.md",
        "dependencies": "dependencies.md",
        "decisions": "decisions.md",
    }
    for key, fname in mapping.items():
        text = str(data.get(key, "")).strip()
        if text:
            (root / fname).write_text(f"# {titles[key]}\n\n{text}\n", encoding="utf-8")
    return True


def run_project_analysis(
    workspace: Path,
    model_id: str | None = None,
    use_llm: bool = True,
    status_cb: Any = None,
) -> dict[str, Any]:
    def log(msg: str) -> None:
        if status_cb:
            status_cb(msg)

    log("Collecting project facts…")
    facts = collect_project_facts(workspace)
    log("Writing heuristic project memory…")
    write_heuristic_memory(workspace, facts)
    llm_ok = False
    if use_llm and model_id:
        log("Refining memory with local model (optional)…")
        llm_ok = _llm_refine_memory(workspace, model_id, facts)
        if llm_ok:
            log("LLM refinement complete.")
        else:
            log("LLM refinement skipped (parse/offline); heuristic memory kept.")
    return {"success": True, "llm_refined": llm_ok, "manifests": list(facts.get("manifests", {}))}


def memory_is_stale(workspace: Path) -> bool:
    root = project_memory_root(workspace)
    overview = root / "overview.md"
    if not overview.is_file():
        return True
    text = overview.read_text(encoding="utf-8", errors="replace")
    return "Not yet analyzed" in text
