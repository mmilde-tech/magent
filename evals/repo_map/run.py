# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Does repo_map put the right file near the top? No model needed.

python -m evals.repo_map.run
"""

from __future__ import annotations

import json
from pathlib import Path

from core.repo_map import collect_source_files, score_files

ROOT = Path(__file__).resolve().parents[2]


def ranks() -> list[tuple[str, int]]:
    """(task, best position of an expected file; 0 = not found) per case."""
    cases = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
    files = collect_source_files(ROOT)
    out = []
    for case in cases:
        scores = score_files(ROOT, files, user_text=case["task"])
        order = sorted(scores, key=lambda rel: (scores[rel], rel), reverse=True)
        out.append((case["task"], min((order.index(f) + 1 for f in case["any"] if f in order), default=0)))
    return out


def main() -> None:
    rows = ranks()
    for task, rank in rows:
        print(f"{rank or '-':>4}  {task}")
    for top in (3, 12):
        print(f"top {top}: {sum(0 < r <= top for _, r in rows)}/{len(rows)}")


if __name__ == "__main__":
    main()
