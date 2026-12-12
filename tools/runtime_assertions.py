# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Playwright-based behavioral checks (computed style, evaluate, no JS errors)."""

from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Any

from security.workspace_guard import resolve_in_workspace

_MAX_EXPRESSION_LEN = 4000
_MAX_STEPS = 24


class RuntimeAssertionError(Exception):
    def __init__(self, message: str, *, step_index: int | None = None) -> None:
        super().__init__(message)
        self.step_index = step_index


def _playwright_install_hint() -> str:
    return (
        "From your mAgent folder run once: "
        ".venv\\Scripts\\python -m playwright install chromium"
    )


def _playwright_missing() -> str | None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return (
            "Playwright not installed in mAgent venv — pip install -r requirements.txt "
            f"and: {_playwright_install_hint()}"
        )
    try:
        with sync_playwright() as pw:
            exe = Path(pw.chromium.executable_path)
            if not exe.is_file():
                return f"Playwright Chromium browser missing — {_playwright_install_hint()}"
    except Exception as exc:
        msg = str(exc).strip()
        if "Executable doesn't exist" in msg or "playwright install" in msg.lower():
            return f"Playwright Chromium browser missing — {_playwright_install_hint()}"
        return f"Playwright not ready — {msg[:160]}. {_playwright_install_hint()}"
    return None


def _normalize_page(workspace: Path, page: str) -> str:
    rel = page.replace("\\", "/").lstrip("/")
    target = resolve_in_workspace(workspace, rel)
    if not target.is_file():
        raise RuntimeAssertionError(f"Page not found: {rel}")
    return rel


def _check_style_rules(
    value: str,
    rules: dict[str, Any],
    *,
    label: str,
) -> list[str]:
    failures: list[str] = []
    if rules.get("not_equals") is not None and value == str(rules["not_equals"]):
        failures.append(f"{label}: expected not equal {rules['not_equals']!r}, got {value!r}")
    if rules.get("equals") is not None and value != str(rules["equals"]):
        failures.append(f"{label}: expected {rules['equals']!r}, got {value!r}")
    if contains := rules.get("contains"):
        if str(contains) not in value:
            failures.append(f"{label}: expected to contain {contains!r}, got {value!r}")
    if not_contains := rules.get("not_contains"):
        if str(not_contains) in value:
            failures.append(f"{label}: must not contain {not_contains!r}, got {value!r}")
    if min_len := rules.get("min_length"):
        if len(value) < int(min_len):
            failures.append(f"{label}: length {len(value)} < min_length {min_len}")
    if pattern := rules.get("regex"):
        if not re.search(str(pattern), value):
            failures.append(f"{label}: does not match regex {pattern!r}")
    if pattern := rules.get("not_regex"):
        if re.search(str(pattern), value):
            failures.append(f"{label}: must not match regex {pattern!r}")
    return failures


def _css_prop_js(prop: str) -> str:
    if "-" in prop:
        return prop
    return re.sub(r"(?<!^)(?=[A-Z])", "-", prop).lower()


def _computed_style(page: Any, selector: str, prop: str) -> str:
    kebab = _css_prop_js(prop)
    expr = f"""() => {{
        const el = document.querySelector({selector!r});
        if (!el) return null;
        const cs = getComputedStyle(el);
        return cs.getPropertyValue({kebab!r}) || cs[{prop!r}] || '';
    }}"""
    val = page.evaluate(expr)
    if val is None:
        raise RuntimeAssertionError(f"Element not found for computed style: {selector}")
    return str(val).strip()


def _run_step(page: Any, step: dict[str, Any], js_errors: list[str], idx: int) -> None:
    if step.get("sleep_ms"):
        page.wait_for_timeout(int(step["sleep_ms"]))
        return

    if step.get("assert_computed_style"):
        style = step["assert_computed_style"]
        selector = style.get("selector")
        prop = style.get("property", "backgroundImage")
        if not selector:
            raise RuntimeAssertionError("assert_computed_style requires selector")
        val = _computed_style(page, str(selector), str(prop))
        label = f"computed {prop} on {selector}"
        fails = _check_style_rules(val, style, label=label)
        if fails:
            raise RuntimeAssertionError(fails[0])
        return

    if step.get("assert_style_changed"):
        changed = step["assert_style_changed"]
        selector = changed.get("selector")
        prop = changed.get("property", "backgroundImage")
        after = changed.get("after") or {}
        if not selector:
            raise RuntimeAssertionError("assert_style_changed requires selector")
        before = _computed_style(page, str(selector), str(prop))
        if expr := after.get("evaluate"):
            page.evaluate(expr if expr.strip().startswith("(") else f"() => {{ {expr} }}")
        elif after.get("click"):
            page.locator(str(after["click"])).first.click(timeout=5000)
        page.wait_for_timeout(int(changed.get("wait_ms", 80)))
        after_val = _computed_style(page, str(selector), str(prop))
        if after_val == before:
            raise RuntimeAssertionError(
                f"{prop} on {selector} unchanged ({before!r}) after action — UI may not be wired"
            )
        return

    if step.get("assert_evaluate"):
        eval_assert = step["assert_evaluate"]
        expr = eval_assert.get("expression") or eval_assert.get("eval")
        if not expr:
            raise RuntimeAssertionError("assert_evaluate requires expression")
        ok = page.evaluate(expr if expr.strip().startswith("(") else f"() => {{ {expr} }}")
        if not ok:
            msg = eval_assert.get("message") or "assert_evaluate returned falsy"
            raise RuntimeAssertionError(str(msg))
        return

    if step.get("assert_no_js_errors"):
        if js_errors:
            raise RuntimeAssertionError(f"JS errors on page: {js_errors[0][:400]}")
        return

    if sel := step.get("wait_for"):
        timeout = int(step.get("timeout_ms", 8000))
        page.wait_for_selector(str(sel), state="visible", timeout=timeout)
        return

    if step.get("click"):
        page.locator(str(step["click"])).first.click(timeout=5000)
        page.wait_for_timeout(50)
        return

    if step.get("fill"):
        loc = str(step["fill"]["selector"])
        page.locator(loc).first.fill(str(step["fill"]["value"]), timeout=5000)
        return

    if expr := step.get("evaluate"):
        if len(expr) > _MAX_EXPRESSION_LEN:
            raise RuntimeAssertionError(f"evaluate expression too long (>{_MAX_EXPRESSION_LEN})")
        page.evaluate(expr if expr.strip().startswith("(") else f"() => {{ {expr} }}")
        return

    if len(step) == 1:
        key = next(iter(step))
        raise RuntimeAssertionError(f"Unknown runtime step {key!r}")
    raise RuntimeAssertionError(f"Unknown runtime step: {step!r}")


def run_runtime_assertions(
    workspace: Path,
    page: str,
    steps: list[dict[str, Any]],
) -> dict[str, Any]:
    """Load page over local HTTP; run steps; return {success, failures, page}."""
    miss = _playwright_missing()
    if miss:
        return {"success": False, "error": miss, "passed": False}

    if not steps:
        return {"success": False, "error": "No assertion steps provided.", "passed": False}
    if len(steps) > _MAX_STEPS:
        return {
            "success": False,
            "error": f"Too many steps (max {_MAX_STEPS}).",
            "passed": False,
        }

    try:
        page_rel = _normalize_page(workspace, page)
    except RuntimeAssertionError as e:
        return {"success": False, "error": str(e), "passed": False}

    from playwright.sync_api import sync_playwright

    from tools.builtin_web_smoke import _free_port, _serve

    port = _free_port()
    server = _serve(workspace, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}/{page_rel}"
    js_errors: list[str] = []
    failures: list[str] = []
    steps_run = 0

    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(headless=True)
            except Exception as exc:
                msg = str(exc).strip()
                hint = _playwright_install_hint()
                if "Executable doesn't exist" in msg:
                    return {
                        "success": False,
                        "passed": False,
                        "error": f"Playwright Chromium missing. {hint}",
                    }
                return {
                    "success": False,
                    "passed": False,
                    "error": f"Playwright launch failed: {msg[:200]}. {hint}",
                }
            try:
                pg = browser.new_page(viewport={"width": 1280, "height": 720})
                pg.on("pageerror", lambda err: js_errors.append(str(err)))
                resp = pg.goto(url, wait_until="domcontentloaded", timeout=25_000)
                if resp is None or not resp.ok:
                    status = resp.status if resp else "no response"
                    return {
                        "success": True,
                        "passed": False,
                        "page": page_rel,
                        "failures": [f"GET {page_rel} failed (HTTP {status})"],
                    }
                pg.wait_for_timeout(100)
                for i, step in enumerate(steps):
                    if not isinstance(step, dict):
                        failures.append(f"Step {i + 1}: must be an object")
                        break
                    try:
                        _run_step(pg, step, js_errors, i)
                        steps_run = i + 1
                    except RuntimeAssertionError as e:
                        failures.append(f"Step {i + 1}: {e}")
                        steps_run = i + 1
                        break
                    except Exception as e:
                        kind = type(e).__name__
                        if kind == "TimeoutError" or "Timeout" in kind:
                            failures.append(f"Step {i + 1}: Timed out — {e}")
                            steps_run = i + 1
                            break
                        raise
            finally:
                browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=2)

    if not failures and js_errors:
        failures.append(f"JavaScript error: {js_errors[0][:400]}")

    passed = not failures
    out: dict[str, Any] = {
        "success": True,
        "passed": passed,
        "page": page_rel,
        "steps_run": steps_run,
    }
    if failures:
        out["failures"] = failures
        out["hint"] = (
            "Fix the behavior (often JS DOM/CSSOM, not just syntax). "
            "Re-run verify_runtime after edits with the same steps."
        )
    return out


def tool_verify_runtime(
    workspace: Path,
    page: str,
    steps: list[dict[str, Any]] | Any,
) -> dict[str, Any]:
    """Agent tool: behavioral Playwright checks on a static HTML page."""
    if not isinstance(steps, list):
        return {
            "success": False,
            "passed": False,
            "error": "steps must be a JSON array of step objects.",
        }
    clean: list[dict[str, Any]] = []
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            return {
                "success": False,
                "passed": False,
                "error": f"Step {i + 1} must be an object.",
            }
        clean.append(step)
    return run_runtime_assertions(workspace, page or "index.html", clean)