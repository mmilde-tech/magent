# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Bake markdown docs into setup-guide-docs.js for SETUP_GUIDE.html (offline-friendly)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "setup-guide-docs.js"

DOC_PATHS = [
    "docs/MAGENT_KIT.md",
    "docs/LLAMA_SERVER.md",
    "docs/QUICKSTART.md",
    "docs/DESKTOP_EDITION.md",
    "README.md",
    "docs/MCP.md",
    "docs/TRUST_AND_VERIFICATION.md",
    "docs/PLAYWRIGHT_VERIFY.md",
    "docs/RUNTIME_VERIFY.md",
    "docs/RELIABLE_STATIC_WEB.md",
    "docs/EDIT_EVAL_LIVE.md",
    "docs/EVALS.md",
    "docs/SHELL_SAFETY.md",
    "docs/STABILIZATION.md",
    "docs/NEXT_IMPROVEMENT_PLAN.md",
]


def _strip_readme_preamble(text: str) -> str:
    if text.startswith("<!--"):
        end = text.find("-->")
        if end != -1:
            text = text[end + 3 :].lstrip("\n")
    return text


def _render_md(text: str) -> str:
    try:
        import markdown
    except ImportError as exc:
        raise SystemExit(
            "Install markdown: pip install markdown  (or pip install -r requirements-dev.txt)"
        ) from exc
    return markdown.markdown(
        text,
        extensions=["fenced_code", "tables", "sane_lists"],
        output_format="html5",
    )


def _title_from_md(text: str, fallback: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def main() -> int:
    payload: dict[str, dict[str, str]] = {}
    for rel in DOC_PATHS:
        path = ROOT / rel
        if not path.is_file():
            print(f"skip missing {rel}", file=sys.stderr)
            continue
        raw = path.read_text(encoding="utf-8")
        if rel == "README.md":
            raw = _strip_readme_preamble(raw)
        payload[rel.replace("\\", "/")] = {
            "title": _title_from_md(raw, path.stem),
            "html": _render_md(raw),
        }
    js = (
        "// Auto-generated — run: python scripts/embed_setup_guide_docs.py\n"
        "window.MAGENT_GUIDE_DOCS = "
        + json.dumps(payload, ensure_ascii=False)
        + ";\n"
    )
    OUT.write_text(js, encoding="utf-8")
    print(f"Wrote {OUT} ({len(payload)} docs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())