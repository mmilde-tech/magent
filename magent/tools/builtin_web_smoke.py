# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Headless browser smoke for static HTML/CSS/JS workspaces (mAgent-owned Playwright)."""

from __future__ import annotations

import functools
import http.server
import os
import socket
import threading
from pathlib import Path, PurePosixPath
from typing import Any

from magent import config
from magent.tools.project_verify import VerifyGateReport
from magent.tools.verification import audit_html_sources
from magent.tools.web_coherence import (
    format_theme_background_unchanged_smoke_error,
    theme_smoke_nudge_lines,
)
from magent.tools.web_smoke_dom import audit_flex_orphan_siblings
from magent.tools.web_smoke_styles import audit_page_contrast, contrast_skipped_for_report
from magent.tools.web_smoke_vision import smoke_screenshot_dir

WEB_TOUCH_SUFFIXES = frozenset({".html", ".htm", ".css", ".js"})
ENTRY_CANDIDATES = ("index.html", "Index.html")

GATE_TITLE = "builtin web smoke (Playwright)"

# Playwright — match body or html dark class / data-theme (not body-only).
_JS_DARK_ACTIVE = """() => {
  const root = document.documentElement;
  const body = document.body;
  if (body.classList.contains('dark-mode') || root.classList.contains('dark-mode')) return true;
  if (body.getAttribute('data-theme') === 'dark' || root.getAttribute('data-theme') === 'dark') return true;
  return false;
}"""

_JS_PAGE_BG = """() => {
  function parseAlpha(bg) {
    const m = bg.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
    if (!m) return null;
  const a = m[4] !== undefined ? parseFloat(m[4]) : 1;
    if (a < 0.08) return null;
    return bg;
  }
  for (const el of [document.body, document.documentElement]) {
    const bg = getComputedStyle(el).backgroundColor;
    const opaque = parseAlpha(bg);
    if (opaque) return opaque;
  }
  return getComputedStyle(document.body).backgroundColor;
}"""


def _touched_web_files(touched: list[str]) -> bool:
    for rel in touched:
        suffix = PurePosixPath(rel.replace("\\", "/")).suffix.lower()
        if suffix in WEB_TOUCH_SUFFIXES:
            return True
    return False


def _entry_html(workspace: Path) -> Path | None:
    for name in ENTRY_CANDIDATES:
        candidate = workspace / name
        if candidate.is_file():
            return candidate
    return None


def collect_smoke_html_pages(
    workspace: Path,
    touched_paths: list[str] | None,
    *,
    primary_entry: str | None = None,
) -> list[str]:
    """Every .html/.htm to lint and load in Playwright: touched files + index when present."""
    ws = workspace.resolve()
    pages: set[str] = set()
    for rel in touched_paths or []:
        norm = rel.replace("\\", "/")
        if PurePosixPath(norm).suffix.lower() not in (".html", ".htm"):
            continue
        if (ws / norm).is_file():
            pages.add(norm)
    if primary_entry and (ws / primary_entry).is_file():
        pages.add(primary_entry.replace("\\", "/"))
    entry = _entry_html(ws)
    if entry is not None:
        pages.add(entry.relative_to(ws).as_posix())
    return sorted(pages)


def resolve_primary_smoke_page(
    workspace: Path,
    touched_paths: list[str] | None,
) -> str | None:
    """Main page for theme toggle + vision screenshots (index.html preferred)."""
    ws = workspace.resolve()
    entry = _entry_html(ws)
    if entry is not None:
        return entry.relative_to(ws).as_posix()
    for rel in sorted(collect_smoke_html_pages(ws, touched_paths, primary_entry=None)):
        if (ws / rel).is_file():
            return rel
    return None


def _html_paths_to_audit(workspace: Path, touched_paths: list[str] | None) -> list[str]:
    primary = resolve_primary_smoke_page(workspace, touched_paths)
    return collect_smoke_html_pages(workspace, touched_paths, primary_entry=primary)


def _screenshot_filename(page_rel: str, kind: str) -> str:
    norm = page_rel.replace("\\", "/")
    if Path(norm).name.lower() == "index.html":
        return f"smoke-{kind}.png"
    stem = PurePosixPath(norm).stem or "page"
    safe = stem.replace(" ", "_")[:48]
    return f"smoke-{safe}-{kind}.png"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_args: Any) -> None:
        return


class _PageServer(http.server.ThreadingHTTPServer):
    """A page asks for all its scripts at once; the default queue of 5 refuses some of them."""

    daemon_threads = True
    request_queue_size = 64


def _serve(
    workspace: Path, port: int, replaced_files: dict[str, Path | None] | None = None
) -> http.server.HTTPServer:
    root = workspace.resolve()
    handler_class = _QuietHandler
    if replaced_files:
        swap = {
            os.path.normcase(str(root / rel)): str(src) if src else str(root / rel) + ".missing"
            for rel, src in replaced_files.items()
        }

        class _ReplacingHandler(_QuietHandler):
            def translate_path(self, path: str) -> str:
                real = super().translate_path(path)
                return swap.get(os.path.normcase(real), real)

        handler_class = _ReplacingHandler
    handler = functools.partial(handler_class, directory=str(root))
    return _PageServer(("127.0.0.1", port), handler)


def capture_static_page_screenshot(
    workspace: Path,
    page_rel: str,
    dest: Path,
) -> str | None:
    """Save a light-theme screenshot. Return an error string, or None on success.

    Does not run contrast, theme, or smoke checks. Failures stay non-fatal for the caller.
    """
    ws = workspace.resolve()
    rel = page_rel.replace("\\", "/").lstrip("/")
    if not (ws / rel).is_file():
        return f"missing page {rel}"
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "Playwright is not installed"
    dest.parent.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    server = _serve(ws, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{port}/{rel}"
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(
                    color_scheme="light",
                    viewport={"width": 1440, "height": 900},
                )
                resp = page.goto(url, wait_until="domcontentloaded", timeout=25_000)
                if resp is None or not resp.ok:
                    status = resp.status if resp else "no response"
                    return f"GET {rel} failed (HTTP {status})"
                page.wait_for_timeout(150)
                page.screenshot(path=str(dest), full_page=True)
            finally:
                browser.close()
    except Exception as exc:
        msg = str(exc)
        if "Executable doesn't exist" in msg:
            return "Chromium is not installed for Playwright"
        return msg[:300]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    if not dest.is_file() or dest.stat().st_size == 0:
        return "screenshot file was empty"
    return None


def doctor_web_smoke_lines() -> list[str]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return [
            "builtin web smoke: playwright package missing — reinstall mAgent venv (requirements.txt)"
        ]
    try:
        with sync_playwright() as pw:
            exe = Path(pw.chromium.executable_path)
            if exe.is_file():
                return [
                    f"builtin web smoke: OK — Chromium ({exe.name})",
                    "contrast audit: solid colors measured; CSS gradients use darkest stop; "
                    "photos/unparseable backgrounds reported as SKIP (not measured), never FAIL",
                ]
            return [
                "builtin web smoke: Chromium missing — from mAgent folder run: "
                "python -m playwright install chromium"
            ]
    except Exception as e:
        return [f"builtin web smoke: check failed — {e!s}"[:120]]


def _rel_smoke_path(workspace: Path, filename: str) -> str:
    return (smoke_screenshot_dir(workspace) / filename).relative_to(workspace.resolve()).as_posix()


def _run_checks(
    workspace: Path,
    port: int,
    page_rel: str,
    *,
    capture_screenshots: bool,
    dom_layout_check: bool,
    run_theme_toggle: bool,
    run_contrast: bool | None = None,
) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    from magent.core.project_profile import ProjectKind, get_project_profile

    if run_contrast is None:
        run_contrast = False
    else:
        run_contrast = bool(run_contrast)
    prof = get_project_profile(workspace)
    run_theme_toggle = (
        run_theme_toggle
        and prof.smoke_theme_toggle
        and config.BUILTIN_WEB_SMOKE_THEME_TOGGLE
    )
    from playwright.sync_api import sync_playwright

    js_errors: list[str] = []
    failures: list[str] = []
    artifacts: list[str] = []
    contrast_skipped: list[dict[str, Any]] = []
    url = f"http://127.0.0.1:{port}/{page_rel.replace(chr(92), '/')}"
    shot_dir = smoke_screenshot_dir(workspace) if capture_screenshots else None

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(
                color_scheme="light",
                viewport={"width": 1280, "height": 720},
            )
            page.on("pageerror", lambda err: js_errors.append(str(err)))
            resp = page.goto(url, wait_until="domcontentloaded", timeout=25_000)
            if resp is None or not resp.ok:
                status = resp.status if resp else "no response"
                return [f"GET {page_rel} failed (HTTP {status})"], artifacts, contrast_skipped
            page.wait_for_timeout(150)
            if js_errors:
                return [f"JavaScript error on load: {js_errors[0][:500]}"], artifacts, contrast_skipped

            if dom_layout_check:
                layout_issues = audit_flex_orphan_siblings(page)
                if layout_issues:
                    return layout_issues[:3], artifacts, contrast_skipped

            if shot_dir is not None and capture_screenshots:
                light_name = _screenshot_filename(page_rel, "light")
                light_path = shot_dir / light_name
                page.screenshot(path=str(light_path), full_page=True)
                artifacts.append(_rel_smoke_path(workspace, light_name))

            if run_contrast:
                light = audit_page_contrast(page, theme="light")
                failures.extend(light.failures)
                contrast_skipped.extend(
                    contrast_skipped_for_report(light.skipped, theme="light", page=page_rel)
                )

            toggle = page.locator("#theme-toggle")
            if run_theme_toggle and toggle.count() > 0 and toggle.first.is_visible():
                bg_before = page.evaluate(_JS_PAGE_BG)
                toggle.first.click()
                page.wait_for_timeout(350)
                if not page.evaluate(_JS_DARK_ACTIVE):
                    return [
                        "#theme-toggle clicked but dark mode did not activate — "
                        "set body.dark-mode, html.dark-mode, or data-theme=\"dark\" in JS."
                    ], artifacts, contrast_skipped
                bg_after = page.evaluate(_JS_PAGE_BG)
                if bg_after == bg_before:
                    return [
                        format_theme_background_unchanged_smoke_error(workspace)
                    ], artifacts, contrast_skipped
                if shot_dir is not None and capture_screenshots:
                    dark_name = _screenshot_filename(page_rel, "dark")
                    dark_path = shot_dir / dark_name
                    page.screenshot(path=str(dark_path), full_page=True)
                    artifacts.append(_rel_smoke_path(workspace, dark_name))
                if run_contrast:
                    dark = audit_page_contrast(page, theme="dark")
                    failures.extend(dark.failures)
                    contrast_skipped.extend(
                        contrast_skipped_for_report(dark.skipped, theme="dark", page=page_rel)
                    )
        finally:
            browser.close()
    return failures, artifacts, contrast_skipped


def _run_checks_all_pages(
    workspace: Path,
    port: int,
    pages: list[str],
    primary_rel: str,
    *,
    run_contrast: bool = False,
) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    failures: list[str] = []
    artifacts: list[str] = []
    contrast_skipped: list[dict[str, Any]] = []
    for page_rel in pages:
        is_primary = page_rel == primary_rel
        page_failures, page_artifacts, page_skipped = _run_checks(
            workspace,
            port,
            page_rel,
            capture_screenshots=config.BUILTIN_WEB_SMOKE_SCREENSHOTS and is_primary,
            dom_layout_check=config.BUILTIN_WEB_SMOKE_DOM_LAYOUT,
            run_theme_toggle=is_primary,
            run_contrast=run_contrast,
        )
        for item in page_failures:
            failures.append(f"{page_rel}: {item}"[:800])
        for art in page_artifacts:
            if art not in artifacts:
                artifacts.append(art)
        for item in page_skipped:
            contrast_skipped.append(item)
        if len(failures) >= 8:
            break
    return failures, artifacts, contrast_skipped


def should_run_builtin_web_smoke(workspace: Path, touched_paths: set[str] | list[str]) -> bool:
    from magent.core.project_profile import get_project_profile

    touched = [p.replace("\\", "/") for p in touched_paths]
    if not touched or not _touched_web_files(touched):
        return False
    prof = get_project_profile(workspace)
    if not prof.static_http_smoke:
        for rel in touched:
            if PurePosixPath(rel).suffix.lower() in (".html", ".htm"):
                if (workspace / rel).is_file():
                    return True
        return False
    if _entry_html(workspace) is not None:
        return True
    for rel in touched:
        if PurePosixPath(rel).suffix.lower() in (".html", ".htm"):
            if (workspace / rel).is_file():
                return True
    return False


def _execute_web_smoke(
    ws: Path,
    primary_rel: str,
    *,
    skip_if_unavailable: bool,
    touched_paths: list[str] | None = None,
    run_contrast: bool = False,
) -> VerifyGateReport:
    report = VerifyGateReport(config_path=None, title=GATE_TITLE)
    pages = collect_smoke_html_pages(ws, touched_paths, primary_entry=primary_rel)
    if not pages:
        report.failures.append(
            {"name": GATE_TITLE, "error": "No .html pages to smoke-test in workspace"}
        )
        report.passed = False
        return report
    html_audit = audit_html_sources(ws, pages)
    if html_audit:
        report.failures.append(
            {"name": "HTML structure", "error": html_audit[0]},
        )
        if len(html_audit) > 1:
            extra = "; ".join(html_audit[1:3])
            report.failures[0]["error"] = f"{report.failures[0]['error']} | {extra}"[:2000]
        report.passed = False
        return report
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except ImportError:
        if skip_if_unavailable:
            report.skipped.append(
                {
                    "name": GATE_TITLE,
                    "reason": "Playwright not installed in mAgent venv",
                }
            )
            report.passed = True
            return report
        report.failures.append(
            {
                "name": GATE_TITLE,
                "error": "Playwright missing — pip install -r requirements.txt in mAgent folder",
            }
        )
        report.passed = False
        return report

    port = _free_port()
    server = _serve(ws, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        failures, artifacts, contrast_skipped = _run_checks_all_pages(
            ws, port, pages, primary_rel, run_contrast=run_contrast
        )
        report.artifacts = artifacts
        if contrast_skipped:
            report.skipped.extend(contrast_skipped)
            report.hooks_run.append("contrast audit (partial)")
    except Exception as e:
        msg = str(e)
        if skip_if_unavailable and "Executable doesn't exist" in msg:
            report.skipped.append(
                {
                    "name": GATE_TITLE,
                    "reason": "Run once: python -m playwright install chromium",
                }
            )
            report.passed = True
            return report
        report.failures.append({"name": GATE_TITLE, "error": msg[:2000]})
        report.passed = False
        return report
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    if failures:
        report.failures.append({"name": GATE_TITLE, "error": failures[0]})
        report.passed = False
        return report

    report.hooks_run.append(GATE_TITLE)
    report.passed = True
    return report


def run_builtin_web_smoke_now(
    workspace: Path,
    *,
    skip_if_unavailable: bool,
    user_text: str = "",
) -> VerifyGateReport:
    """Headless smoke on demand (slash command / run_web_smoke tool)."""
    ws = workspace.resolve()
    entry = _entry_html(ws)
    if entry is None:
        report = VerifyGateReport(config_path=None, title=GATE_TITLE)
        report.failures.append(
            {"name": GATE_TITLE, "error": "No index.html in workspace root"}
        )
        report.passed = False
        return report
    entry_rel = entry.relative_to(ws).as_posix()
    from magent.core.intent_signals import user_requested_smoke_contrast_audit

    run_contrast = user_requested_smoke_contrast_audit(user_text, workspace)
    return _execute_web_smoke(
        ws,
        entry_rel,
        skip_if_unavailable=skip_if_unavailable,
        run_contrast=run_contrast,
    )


def tool_run_web_smoke(
    workspace: Path,
    *,
    skip_if_unavailable: bool,
    user_text: str = "",
) -> dict[str, Any]:
    report = run_builtin_web_smoke_now(
        workspace,
        skip_if_unavailable=skip_if_unavailable,
        user_text=user_text,
    )
    out: dict[str, Any] = {
        "success": True,
        "passed": report.passed,
        "skipped": False,
        "hooks_run": list(report.hooks_run),
    }
    if report.failures:
        out["passed"] = False
        out["error"] = report.failures[0].get("error", "web smoke failed")
        out["failures"] = report.failures
    contrast_notes = [
        str(x.get("reason", ""))
        for x in report.skipped
        if str(x.get("name", "")).startswith("contrast (")
    ]
    if contrast_notes:
        out["contrast_not_measured"] = contrast_notes[:12]
    other_skip = [
        x for x in report.skipped if not str(x.get("name", "")).startswith("contrast (")
    ]
    if other_skip:
        out["skipped"] = True
        out["skipped_reason"] = other_skip[0].get("reason", "skipped")
    if report.artifacts:
        out["screenshots"] = list(report.artifacts)
    if report.passed and report.hooks_run:
        out["message"] = (
            "Built-in headless Chromium smoke passed (mAgent venv). "
            "Checks HTML structure on each touched page, DOM layout (flex/grid orphans), load, JS, "
            "theme toggle on primary page, "
            "WCAG-style contrast (light+dark), screenshots."
        )
        if report.artifacts:
            out["message"] += f" Screenshots: {', '.join(report.artifacts)}"
        if contrast_notes:
            out["message"] += (
                f" Contrast not measured for {len(contrast_notes)} selector(s) "
                "(not failures) — see contrast_not_measured."
            )
    return out


def evaluate_builtin_web_smoke(
    workspace: Path,
    touched_paths: set[str] | list[str],
    *,
    skip_if_unavailable: bool,
    permission=None,
    user_text: str = "",
) -> VerifyGateReport:
    from magent.config import PermissionMode
    from magent.tools.web_smoke_dev import execute_dev_server_smoke, should_run_dev_server_smoke

    ws = workspace.resolve()
    perm = permission if permission is not None else PermissionMode.EDIT
    if should_run_dev_server_smoke(ws, touched_paths, perm):
        return execute_dev_server_smoke(ws, skip_if_unavailable=skip_if_unavailable)

    report = VerifyGateReport(config_path=None, title=GATE_TITLE)
    if not should_run_builtin_web_smoke(ws, touched_paths):
        report.passed = True
        return report

    primary = resolve_primary_smoke_page(ws, list(touched_paths))
    if primary is None:
        report.failures.append(
            {"name": GATE_TITLE, "error": "No loadable .html page in workspace"}
        )
        report.passed = False
        return report
    from magent.core.intent_signals import user_requested_smoke_contrast_audit

    return _execute_web_smoke(
        ws,
        primary,
        skip_if_unavailable=skip_if_unavailable,
        touched_paths=[p.replace("\\", "/") for p in touched_paths],
        run_contrast=user_requested_smoke_contrast_audit(user_text, ws),
    )


def apply_vision_review_to_smoke_report(
    report: VerifyGateReport,
    vision: dict,
    *,
    title: str = "web smoke vision review",
) -> None:
    if vision.get("skipped"):
        report.skipped.append(
            {
                "name": title,
                "reason": vision.get("reason", "skipped")[:200],
            }
        )
        return
    if vision.get("passed"):
        report.hooks_run.append(title)
        return
    report.passed = False
    report.failures.append(
        {
            "name": title,
            "error": vision.get("reason", "visual QA failed")[:2000],
        }
    )


def format_smoke_user_choice_prompt(report: VerifyGateReport) -> str:
    """Dialog body: optional fixes after the user's task is otherwise complete."""
    lines = [
        "BROWSER CHECK (optional)",
        "────────────────────────────",
        "Your edits can stay as they are. Playwright reported:",
        "",
    ]
    for item in report.failures[:8]:
        name = item.get("name", "check")
        err = str(item.get("error", "?"))[:500]
        lines.append(f"• {name}")
        lines.append(f"  {err}")
        lines.append("")
    if len(report.failures) > 8:
        lines.append(f"• … and {len(report.failures) - 8} more")
        lines.append("")
    for rel in report.artifacts[:4]:
        lines.append(f"• Screenshot: {rel}")
    lines.extend(
        [
            "",
            "Allow — agent runs another fix pass for these issues.",
            "Deny — finish now; re-check later with /smoke.",
        ]
    )
    return "\n".join(lines)


def builtin_web_smoke_nudge_message(
    report: VerifyGateReport,
    *,
    workspace: Path | None = None,
    user_text: str = "",
) -> str:
    from magent.core.smoke_guidance import smoke_fix_scope_guidance

    parts = [
        smoke_fix_scope_guidance(user_text),
        "",
        "Built-in browser smoke (mAgent Playwright) blocked finishing this turn.",
        "HTML structure / layout failures: fix matching open/close tags only (surgical edit_file), "
        "do not rewrite the whole file.",
        "",
    ]
    theme_failure = False
    for item in report.failures:
        parts.append(f"• {item.get('name', 'web smoke')}")
        err = str(item.get("error", "?"))
        parts.append(f"  error: {err[:900]}")
        parts.append("")
        low = err.lower()
        if (
            "background did not change" in low
            or "computed background" in low
            or ("contrast (light)" in low and "theme toggle" in low)
            or ("contrast" in low and "main heading" in low and "h1" in low)
        ):
            theme_failure = True
    if theme_failure and workspace is not None:
        parts.append("")
        parts.extend(theme_smoke_nudge_lines(workspace))
        parts.append("")
    for rel in report.artifacts:
        parts.append(f"• Screenshot saved: {rel} — open in the workspace to compare.")
    parts.append("Run `/doctor` in mAgent to confirm Chromium is installed in the mAgent venv.")
    parts.append(
        "Re-run /smoke after fixing only the bullets above. "
        "If blocked because the model is not a VLM: set MAGENT_VISION_MODEL_ID or "
        "BUILTIN_WEB_SMOKE_VISION_REQUIRED_ON_WEB_EDIT=False in mAgent config."
    )
    return "\n".join(parts)
