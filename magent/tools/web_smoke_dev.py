# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Optional npm run dev smoke for bundler projects (requires shell / FULL)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.core.project_profile import ProjectKind, _read_package_json, get_project_profile
from magent.security.permissions import can_run_shell
from magent.tools.builtin_web_smoke import GATE_TITLE, WEB_TOUCH_SUFFIXES, _touched_web_files
from magent.tools.project_verify import VerifyGateReport

_VITE_LOCAL = re.compile(r"https?://(?:127\.0\.0\.1|localhost):(\d+)", re.I)
_DEV_PORTS = (5173, 3000, 4173, 8080, 5174)


def dev_smoke_npm_script(workspace: Path) -> str | None:
    pkg = _read_package_json(workspace.resolve())
    if not pkg:
        return None
    scripts = pkg.get("scripts") or {}
    if not isinstance(scripts, dict):
        return None
    for key in ("dev", "start", "preview"):
        if scripts.get(key):
            return key
    return None


def should_run_dev_server_smoke(
    workspace: Path,
    touched_paths: set[str] | list[str],
    permission: PermissionMode,
) -> bool:
    if not config.BUILTIN_WEB_SMOKE_DEV_SERVER:
        return False
    if not config.BUILTIN_WEB_SMOKE_ENABLED:
        return False
    if not can_run_shell(permission):
        return False
    if shutil.which("npm") is None:
        return False
    touched = [p.replace("\\", "/") for p in touched_paths]
    if not touched or not _touched_web_files(touched):
        return False
    prof = get_project_profile(workspace)
    if prof.kind != ProjectKind.NODE_APP:
        return False
    if prof.static_http_smoke:
        return False
    return dev_smoke_npm_script(workspace) is not None


def _http_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "magent-smoke/1"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 500
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


def _wait_for_dev_url(proc: subprocess.Popen[str], *, timeout_sec: float) -> str | None:
    deadline = time.monotonic() + timeout_sec
    seen_ports: set[int] = set()
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return None
        if proc.stdout is not None:
            try:
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    for m in _VITE_LOCAL.finditer(line):
                        seen_ports.add(int(m.group(1)))
            except OSError:
                pass
        ports = list(seen_ports) + list(_DEV_PORTS)
        for port in ports:
            for host in ("127.0.0.1", "localhost"):
                url = f"http://{host}:{port}/"
                if _http_ok(url):
                    return url
        time.sleep(0.35)
    return None


def _playwright_dev_smoke(url: str) -> list[str]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return ["dev smoke: Playwright not installed in mAgent venv"]
    js_errors: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.on("pageerror", lambda err: js_errors.append(str(err)))
            resp = page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            if resp is None or not resp.ok:
                status = resp.status if resp else "no response"
                return [f"GET dev server failed (HTTP {status})"]
            page.wait_for_timeout(200)
            if js_errors:
                return [f"JavaScript error on dev server: {js_errors[0][:500]}"]
        finally:
            browser.close()
    return []


def execute_dev_server_smoke(
    workspace: Path,
    *,
    skip_if_unavailable: bool,
) -> VerifyGateReport:
    report = VerifyGateReport(config_path=None, title=f"{GATE_TITLE} (dev server)")
    ws = workspace.resolve()
    script = dev_smoke_npm_script(ws)
    if not script:
        report.passed = True
        return report
    npm = shutil.which("npm")
    if not npm:
        if skip_if_unavailable:
            report.skipped.append({"name": report.title, "reason": "npm not on PATH"})
            report.passed = True
            return report
        report.failures.append({"name": report.title, "error": "npm missing on PATH"})
        report.passed = False
        return report

    env = os.environ.copy()
    env["BROWSER"] = "none"
    env["CI"] = "1"
    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    proc = subprocess.Popen(
        [npm, "run", script],
        cwd=str(ws),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        creationflags=creationflags,
    )
    url: str | None = None
    try:
        url = _wait_for_dev_url(proc, timeout_sec=float(config.BUILTIN_WEB_SMOKE_DEV_TIMEOUT_SEC))
        if not url:
            report.failures.append(
                {
                    "name": report.title,
                    "error": (
                        f"Dev server did not respond within "
                        f"{config.BUILTIN_WEB_SMOKE_DEV_TIMEOUT_SEC}s (npm run {script})"
                    ),
                }
            )
            report.passed = False
            return report
        failures = _playwright_dev_smoke(url)
        if failures:
            report.failures.append({"name": report.title, "error": failures[0][:2000]})
            report.passed = False
            return report
        report.hooks_run.append(f"npm run {script} @ {url}")
        report.passed = True
        return report
    except Exception as exc:
        if skip_if_unavailable:
            report.skipped.append({"name": report.title, "reason": str(exc)[:200]})
            report.passed = True
            return report
        report.failures.append({"name": report.title, "error": str(exc)[:2000]})
        report.passed = False
        return report
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()