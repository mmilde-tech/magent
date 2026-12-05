# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Lightweight index.html load probe — uncaught page errors (brief 2.3)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from tools.builtin_web_smoke import _entry_html, _free_port, _serve


def _norm_err(msg: str) -> str:
    return " ".join(str(msg).split())[:480]


def probe_entry_page_js_errors(workspace: Path) -> dict[str, Any]:
    """Serve workspace index.html; collect pageerror handlers (Playwright in mAgent venv)."""
    entry = _entry_html(workspace)
    if entry is None:
        return {"success": True, "skipped": True, "reason": "no_index_html", "errors": []}
    try:
        import playwright  # noqa: F401
    except ImportError:
        return {
            "success": False,
            "skipped": True,
            "reason": "playwright_missing",
            "errors": [],
        }
    from playwright.sync_api import sync_playwright

    page_rel = entry.name
    port = _free_port()
    server = _serve(workspace, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    js_errors: list[str] = []
    url = f"http://127.0.0.1:{port}/{page_rel}"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 720})
                page.on("pageerror", lambda err: js_errors.append(_norm_err(str(err))))
                resp = page.goto(url, wait_until="domcontentloaded", timeout=20_000)
                if resp is None or not resp.ok:
                    status = resp.status if resp else "no response"
                    return {
                        "success": True,
                        "passed": False,
                        "page": page_rel,
                        "errors": [f"HTTP {status} loading {page_rel}"],
                    }
                page.wait_for_timeout(120)
            finally:
                browser.close()
    except Exception as e:
        return {"success": False, "error": str(e)[:300], "errors": []}
    finally:
        server.shutdown()
        thread.join(timeout=2)
    normalized = [_norm_err(x) for x in js_errors]
    return {
        "success": True,
        "passed": not normalized,
        "page": page_rel,
        "errors": normalized,
    }


def new_js_errors_since_baseline(
    baseline_errors: list[str] | None,
    current_errors: list[str],
) -> list[str]:
    before = {_norm_err(e) for e in (baseline_errors or []) if e}
    return [e for e in current_errors if _norm_err(e) not in before]