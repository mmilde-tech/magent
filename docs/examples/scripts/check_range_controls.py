#!/usr/bin/env python3
"""
Optional Playwright check for range sliders after CSS edits.
Copy to YOUR_WORKSPACE/.local-agent/scripts/check_range_controls.py
and reference from verify.yaml (needs FULL + playwright in mAgent venv).

Usage (from project root):
  python .local-agent/scripts/check_range_controls.py
"""
from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    root = Path.cwd()
    index = root / "index.html"
    if not index.is_file():
        print("No index.html — skipping range control check")
        return 0
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright not installed — run: pip install playwright && playwright install chromium")
        return 0

    url = index.resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(url, wait_until="domcontentloaded")
        count = page.locator('input[type="range"]').count()
        if count == 0:
            print("No range inputs found — ok")
            browser.close()
            return 0
        for i in range(count):
            handle = page.locator('input[type="range"]').nth(i)
            pad = handle.evaluate(
                "el => getComputedStyle(el).paddingTop + getComputedStyle(el).paddingLeft"
            )
            if pad not in ("0px0px", "0px"):
                print(f"FAIL: range input #{i} has padding ({pad}) — thumbs may not drag")
                browser.close()
                return 1
            box = handle.bounding_box()
            if not box or box.get("width", 0) < 8:
                print(f"FAIL: range input #{i} has no usable track width")
                browser.close()
                return 1
        print(f"OK: {count} range input(s), padding 0, track visible")
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())