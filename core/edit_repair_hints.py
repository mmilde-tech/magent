# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Lightweight post-edit hints for common repair patterns (nullable fields, delegation, CSS)."""

from __future__ import annotations

import re
from pathlib import PurePosixPath


def repair_pattern_hints(path: str, content: str) -> list[str]:
    if not (content or "").strip():
        return []
    hints: list[str] = []
    suffix = PurePosixPath(path.replace("\\", "/")).suffix.lower()
    text = content

    if suffix in {".ts", ".tsx", ".js", ".mjs", ".cjs"}:
        if re.search(
            r"event\.target\.getAttribute\s*\(\s*['\"]data-",
            text,
        ):
            hints.append(
                "event.target may be a child control (input/button); read data-* "
                "from the row via closest('[data-…]') or event.currentTarget."
            )
        nullable_fields: set[str] = set()
        for m in re.finditer(r"\b(\w+)\s*:\s*[^;\n}]*\|\s*null\b", text):
            nullable_fields.add(m.group(1))
        for field in nullable_fields:
            unsafe = re.search(
                rf"(?<!\?)\.{re.escape(field)}\.(length|slice|map|forEach|trim|includes)\b",
                text,
            )
            guarded = any(
                tok in text
                for tok in (
                    f"{field}?.",
                    f"{field} &&",
                    f"if ({field}",
                    f"if (profile.{field}",
                    f"if (!{field}",
                )
            )
            if unsafe and not guarded:
                hints.append(
                    f"`{field}` is nullable — guard before property access "
                    f"(?., &&, or an if-check)."
                )

    if suffix == ".css":
        for match in re.finditer(r"(?ms)([^{}]+)\{([^{}]*)\}", text):
            selector, body = match.group(1), match.group(2)
            if ".subtitle" in selector and re.search(r"\bcolor\s*:\s*blue\b", body, re.I):
                hints.append(
                    "Shared selector `.card .subtitle` affects every subtitle — "
                    "add a new rule (e.g. `.title { color: blue; }`) instead of "
                    "recoloring the shared class."
                )
                break
        title_block = re.search(r"(?ms)^\.title\s*\{[^}]*\}", text)
        if title_block and not re.search(r"\bcolor\s*:", title_block.group(0)):
            hints.append("`.title` rule exists but has no color — set `color` on `.title`.")

    return hints[:3]