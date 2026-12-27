"""Regenerate magent/skill_catalog/anthropic.json from a clone of https://github.com/anthropics/skills.

    git clone https://github.com/anthropics/skills /tmp/anthropic-skills
    python scripts/update_anthropic_skills.py /tmp/anthropic-skills

The catalog pins one commit and every file's SHA-256: mAgent downloads a skill only when the user approves it and
refuses files that do not match. Review the diff of the skills (and of TRIGGERS below) before committing a new pin.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "magent" / "skill_catalog" / "anthropic.json"
REPO = "anthropics/skills"

# Skills mAgent offers, with the words that make a request fit (core/skills._trigger_matches: a word also matches
# its longer forms; "x$" only the whole word) and the bundled starter skill each one replaces when it is used.
# Left out: academy-guide, discernment-nudge (Claude product / conversation habits), brand-guidelines (Anthropic's
# own brand), web-artifacts-builder (claude.ai artifacts), doc-coauthoring (no license file).
TRIGGERS: dict[str, dict[str, list[str]]] = {
    "docx": {
        "triggers": ["word document", "word doc", "word file", "docx", "dotx", "letterhead", "tracked changes"],
        "replaces": ["word-document"],
    },
    "pdf": {"triggers": ["pdf"], "replaces": ["pdf-files"]},
    "pptx": {
        "triggers": ["pptx", "potx", "powerpoint", "slide deck", "slides", "presentation", "pitch deck", "deck$"],
        "replaces": ["powerpoint-slides"],
    },
    "xlsx": {
        "triggers": ["xlsx", "xlsm", "excel$", "spreadsheet", "workbook"],
        "replaces": ["excel-spreadsheet"],
    },
    "algorithmic-art": {
        "triggers": ["generative art", "algorithmic art", "flow field", "p5.js", "creative coding", "particle system"],
        "replaces": [],
    },
    "canvas-design": {
        "triggers": ["poster", "visual art", "art piece", "piece of art", "album cover", "flyer"],
        "replaces": [],
    },
    "frontend-design": {
        "triggers": [
            "landing page", "redesign", "visual design", "ui design", "make it look", "look modern",
            "look better", "aesthetic", "typography",
        ],
        "replaces": ["web-design-baseline"],
    },
    "internal-comms": {
        "triggers": [
            "status report", "leadership update", "newsletter", "incident report", "project update",
            "internal comm", "3p update",
        ],
        "replaces": [],
    },
    "mcp-builder": {
        "triggers": [
            "build an mcp", "create an mcp", "write an mcp", "new mcp server", "own mcp server", "fastmcp",
            "mcp sdk",
        ],
        "replaces": [],
    },
    "skill-creator": {
        "triggers": ["create a skill", "write a skill", "new skill", "skill.md", "improve the skill", "skill description"],
        "replaces": [],
    },
    "slack-gif-creator": {"triggers": ["slack gif", "gif for slack", "animated gif"], "replaces": []},
    "theme-factory": {
        "triggers": ["apply a theme", "color theme", "colour theme", "pick a theme", "font pairing", "theme factory"],
        "replaces": [],
    },
    "webapp-testing": {
        "triggers": ["playwright", "e2e test", "end-to-end test", "browser test", "test the web app", "test my web app"],
        "replaces": [],
    },
    "claude-api": {
        "triggers": [
            "claude api", "anthropic api", "anthropic sdk", "@anthropic-ai", "messages api", "claude agent sdk",
            "managed agents",
        ],
        "replaces": [],
    },
}


def _front_matter(text: str) -> dict[str, str]:
    """name / description (also YAML block scalars ``>`` and ``|-``)."""
    if not text.startswith("---"):
        return {}
    block = text[3:].split("\n---", 1)[0]
    out: dict[str, str] = {}
    key = ""
    for line in block.splitlines():
        m = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            out[key] = "" if val in (">", "|", "|-", ">-") else val.strip("\"'")
        elif key and line.startswith((" ", "\t")):
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def _git(clone: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(clone), *args], capture_output=True, check=True).stdout


def main(clone: Path) -> int:
    commit = _git(clone, "rev-parse", "HEAD").decode().strip()
    # Bytes as committed (what raw.githubusercontent.com serves) — never the checkout, which
    # core.autocrlf may have converted.
    listing = _git(clone, "ls-tree", "-r", "--name-only", "-z", commit, "skills/").decode("utf-8").split("\0")
    skills = {}
    for name, extra in TRIGGERS.items():
        prefix = f"skills/{name}/"
        paths = sorted(p for p in listing if p.startswith(prefix))
        blobs = {p[len(prefix):]: _git(clone, "show", f"{commit}:{p}") for p in paths}
        if "SKILL.md" not in blobs:
            print(f"missing: {name}", file=sys.stderr)
            return 1
        if "Apache License" not in blobs.get("LICENSE.txt", b"")[:400].decode("utf-8", "replace"):
            print(f"{name}: no Apache-2.0 LICENSE.txt — not added", file=sys.stderr)
            return 1
        text = blobs["SKILL.md"].decode("utf-8")
        meta = _front_matter(text)
        files = [[rel, len(data), hashlib.sha256(data).hexdigest()] for rel, data in blobs.items()]
        skills[name] = {
            "description": " ".join(meta.get("description", "").split())[:500],
            "license": "Apache-2.0",
            "skill_md_chars": len(text),
            **extra,
            "files": files,
        }
    catalog = {
        "source": "Anthropic public skills",
        "repo": REPO,
        "commit": commit,
        "url": f"https://github.com/{REPO}",
        "raw": f"https://raw.githubusercontent.com/{REPO}/{commit}/skills",
        "license_note": "Each skill is Apache-2.0 (LICENSE.txt in its folder), copyright Anthropic, PBC.",
        "skills": skills,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(catalog, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    total = sum(f[1] for s in skills.values() for f in s["files"])
    print(f"{OUT}: {len(skills)} skills at {commit[:12]}, {total // 1024} KB if all were downloaded")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(Path(sys.argv[1])))
