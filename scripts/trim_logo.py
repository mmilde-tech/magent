# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Remove solid backdrop and trim mAgent logo; writes magent.png at repo root."""
from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "magent.jpg"
OUT = ROOT / "magent.png"


def _rgb(px: tuple[int, ...]) -> tuple[int, int, int]:
    return px[0], px[1], px[2]


def _bg_color(img: Image.Image) -> tuple[int, int, int]:
    w, h = img.size
    px = img.load()
    samples = [
        _rgb(px[0, 0]),
        _rgb(px[w - 1, 0]),
        _rgb(px[0, h - 1]),
        _rgb(px[w - 1, h - 1]),
        _rgb(px[w // 2, 0]),
        _rgb(px[0, h // 2]),
    ]
    r = sum(s[0] for s in samples) // len(samples)
    g = sum(s[1] for s in samples) // len(samples)
    b = sum(s[2] for s in samples) // len(samples)
    return r, g, b


def _dist(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(c1, c2)))


def main() -> int:
    if not SRC.is_file() and OUT.is_file():
        src = OUT.convert("RGB")
        img = src.convert("RGBA")
    elif SRC.is_file():
        img = Image.open(SRC).convert("RGBA")
    else:
        print(f"Missing {SRC}", file=sys.stderr)
        return 1

    bg = _bg_color(img.convert("RGB"))
    tol = 42
    edge_tol = 58
    w, h = img.size
    px = img.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            d = _dist((r, g, b), bg)
            near_edge = x < 2 or y < 2 or x >= w - 2 or y >= h - 2
            cut = edge_tol if near_edge else tol
            if d <= cut:
                px[x, y] = (r, g, b, 0)
            else:
                if d < cut + 28:
                    # Soften anti-aliased fringe on the old background.
                    alpha = int(255 * (d - cut) / 28)
                    px[x, y] = (r, g, b, alpha)
                else:
                    px[x, y] = (r, g, b, 255)

    bbox = img.getbbox()
    if not bbox:
        print("Logo fully transparent — check tolerance", file=sys.stderr)
        return 1
    pad = 4
    left = max(0, bbox[0] - pad)
    top = max(0, bbox[1] - pad)
    right = min(w, bbox[2] + pad)
    bottom = min(h, bbox[3] + pad)
    cropped = img.crop((left, top, right, bottom))
    cropped.save(OUT, optimize=True)
    print(f"Wrote {OUT} ({cropped.size[0]}x{cropped.size[1]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())