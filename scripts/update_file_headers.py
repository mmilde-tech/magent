# One-off / occasional: align source file taglines with llama-server default.
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLD = "local llama-server coding agent"
NEW = "local llama-server coding agent"
EXTRA = [
    "# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)",
    "# Free use; no sale, rebrand, or profit from this software.",
    "# See LICENSE.",
]
SKIP = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "magent-web",
}


def should_skip(path: Path) -> bool:
    return any(part in SKIP for part in path.parts)


def main() -> None:
    replaced = 0
    inserted = 0
    for path in ROOT.rglob("*"):
        if not path.is_file() or should_skip(path):
            continue
        if path.suffix not in {".py", ".bat", ".ps1", ".html"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        new_text = text.replace(OLD, NEW)
        if path.suffix == ".py" and new_text.startswith("# Copyright"):
            lines = new_text.splitlines(keepends=True)
            head = "".join(lines[:12])
            if "mAgent —" not in head:
                new_text = "".join([lines[0]] + [line + "\n" for line in EXTRA] + lines[1:])
                inserted += 1
        if new_text != text:
            if path.suffix.lower() in {".bat", ".cmd"}:
                path.write_text(new_text, encoding="utf-8", newline="\r\n")
            else:
                path.write_text(new_text, encoding="utf-8", newline="\n")
            if OLD in text:
                replaced += 1
    print(f"replaced_tagline_in={replaced} inserted_header_in={inserted}")


if __name__ == "__main__":
    main()