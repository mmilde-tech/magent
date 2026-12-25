# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Playwright-based behavioral checks (computed style, evaluate, no JS errors)."""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

from magent.security.workspace_guard import resolve_in_workspace
from magent.tools.canvas_probe import INIT_SCRIPT, canvas_failure, probe_canvases

_MAX_EXPRESSION_LEN = 4000
_MAX_STEPS = 24


class RuntimeAssertionError(Exception):
    def __init__(self, message: str, *, step_index: int | None = None) -> None:
        super().__init__(message)
        self.step_index = step_index


def _playwright_install_hint() -> str:
    import sys

    # The interpreter running mAgent is the one that needs the browser (venv, pipx or kit).
    return f'Run once: "{sys.executable}" -m playwright install chromium'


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


STEP_FORMAT_HELP = (
    'Valid steps (one key each): {"wait_for": "canvas"}, {"sleep_ms": 1500}, '
    '{"click": "#btn"}, {"fill": {"selector": "#q", "value": "x"}}, '
    '{"hover": "#card"}, {"press": "Delete"}, {"press": {"selector": "#q", "key": "Enter"}}, '
    '{"drag": {"selector": "#handle", "dx": 40, "dy": 0}}, '
    '{"drag": {"from": [100, 80], "to": [160, 80], "modifiers": ["Shift"]}}, '
    '{"evaluate": "() => document.title"} (its value is returned), '
    '{"assert_evaluate": {"expression": "() => !!document.querySelector(\'canvas\')", '
    '"message": "no canvas"}}, {"assert_no_js_errors": true}, '
    '{"assert_canvas_drawn": "#canvas"} (not blank), {"assert_canvas_animates": "#canvas"}, '
    '{"assert_computed_style": {"selector": "body", "property": "color", ...}}.'
)

CANVAS_STEPS = ("assert_canvas_drawn", "assert_canvas_animates")

_TYPE_ALIASES = {
    "wait_for": "wait_for", "waitfor": "wait_for", "wait_for_selector": "wait_for",
    "waitforselector": "wait_for",
    "wait": "sleep_ms", "sleep": "sleep_ms", "sleep_ms": "sleep_ms", "delay": "sleep_ms",
    "timeout": "sleep_ms", "wait_for_timeout": "sleep_ms", "waitfortimeout": "sleep_ms",
    "evaluate": "evaluate", "eval": "evaluate",
    "assert_evaluate": "assert_evaluate", "assert": "assert_evaluate",
    "click": "click", "fill": "fill", "hover": "hover", "type": "fill",
    "press": "press", "key": "press", "keypress": "press", "drag": "drag",
    "assert_no_js_errors": "assert_no_js_errors", "no_js_errors": "assert_no_js_errors",
    "assert_canvas_drawn": "assert_canvas_drawn", "assert_canvas_animates": "assert_canvas_animates",
}


def normalize_step(step: dict[str, Any]) -> dict[str, Any]:
    """Accept the Playwright-style ``{"type": ..., "selector": ...}`` form models often write."""
    kind = step.get("type") or step.get("action")
    if not isinstance(kind, str):
        return step
    target = _TYPE_ALIASES.get(kind.strip().lower().replace("-", "_"))
    if target is None:
        target = _TYPE_ALIASES.get(kind.strip().lower().replace("-", "").replace("_", ""))
    if target is None:
        return step
    sel = step.get("selector")
    expr = step.get("expression") or step.get("expr") or step.get("script")
    if target == "wait_for" and sel:
        out: dict[str, Any] = {"wait_for": sel}
        if step.get("timeout_ms") or step.get("timeout"):
            out["timeout_ms"] = step.get("timeout_ms") or step.get("timeout")
        return out
    if target == "sleep_ms":
        ms = step.get("ms") or step.get("sleep_ms") or step.get("duration") or step.get("timeout")
        return {"sleep_ms": int(ms)} if ms else step
    if target == "evaluate" and expr:
        return {"evaluate": str(expr)}
    if target == "assert_evaluate" and expr:
        return {"assert_evaluate": {"expression": str(expr), "message": step.get("message", "")}}
    if target == "click" and sel:
        return {"click": sel}
    if target == "fill" and sel:
        return {"fill": {"selector": sel, "value": step.get("value", step.get("text", ""))}}
    if target == "hover" and sel:
        return {"hover": sel}
    if target == "press" and (step.get("key") or step.get("value")):
        return {"press": {"selector": sel, "key": step.get("key") or step.get("value")}}
    if target == "drag":
        return {"drag": {k: v for k, v in step.items() if k not in ("type", "action")}}
    if target == "assert_no_js_errors":
        return {"assert_no_js_errors": True}
    if target in CANVAS_STEPS:
        return {target: sel or True}
    return step


_FUNCTION_LIKE = re.compile(r"\s*(?:async\b\s*)?(?:\(|function\b|[A-Za-z_$][\w$]*\s*=>)")


def _script(expression: str) -> str:
    """Playwright evaluates an expression as is; only a bare ``return`` needs a function body."""
    if re.search(r"\breturn\b", expression) and not _FUNCTION_LIKE.match(expression):
        return f"() => {{ {expression} }}"
    return expression


def _point(page: Any, where: Any, label: str) -> tuple[float, float]:
    """Page coordinates from [x, y] or from the centre of a selector."""
    if isinstance(where, (list, tuple)) and len(where) == 2:
        return float(where[0]), float(where[1])
    if not isinstance(where, str) or not where:
        raise StepFormatError(f"drag needs {label} as a selector or [x, y]. {STEP_FORMAT_HELP}")
    target = page.locator(where).first
    target.scroll_into_view_if_needed(timeout=5000)
    box = target.bounding_box(timeout=5000)
    if not box:
        raise RuntimeAssertionError(f"Element is not visible, cannot drag: {where}")
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _drag(page: Any, spec: Any) -> None:
    if not isinstance(spec, dict):
        raise StepFormatError(f"drag must be an object. {STEP_FORMAT_HELP}")
    x, y = _point(page, spec.get("from") or spec.get("selector"), "selector or from")
    if spec.get("to"):
        to_x, to_y = _point(page, spec["to"], "to")
    elif spec.get("dx") or spec.get("dy"):
        to_x, to_y = x + float(spec.get("dx") or 0), y + float(spec.get("dy") or 0)
    else:
        raise StepFormatError(f"drag needs dx/dy or to. {STEP_FORMAT_HELP}")
    modifiers = [str(m) for m in spec.get("modifiers") or []]
    page.mouse.move(x, y)
    for key in modifiers:
        page.keyboard.down(key)
    try:
        page.mouse.down()
        # Several moves: pages often start a drag only after the first pixels.
        page.mouse.move(to_x, to_y, steps=8)
        page.mouse.up()
    finally:
        for key in reversed(modifiers):
            page.keyboard.up(key)
    page.wait_for_timeout(50)


class StepFormatError(RuntimeAssertionError):
    """The step itself is malformed — not a page failure."""


def _shorten(value: Any, cap: int = 600) -> str:
    try:
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        text = str(value)
    return text if len(text) <= cap else text[:cap] + "…"


def _run_step(
    page: Any,
    step: dict[str, Any],
    js_errors: list[str],
    idx: int,
    values: list[dict[str, Any]] | None = None,
    coverage: Any = None,
) -> None:
    step = normalize_step(step)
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
            page.evaluate(_script(expr))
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
        got = page.evaluate(_script(expr))
        if not got:
            msg = eval_assert.get("message") or "assert_evaluate returned falsy"
            raise RuntimeAssertionError(f"{msg} (got {_shorten(got, 200)})")
        return

    for name in CANVAS_STEPS:
        if want := step.get(name):
            if isinstance(want, dict):
                want = want.get("selector")
            selector = want if isinstance(want, str) else "canvas"
            motion = name == "assert_canvas_animates"
            rows = probe_canvases(page, selector, motion=motion)
            if canvas_failure(rows, motion=motion) is None:
                return
            chain = ""
            if coverage is not None and any(not r["context"] and not r["refused"] for r in rows):
                chain = coverage(r"\.getContext\s*\(")
            raise RuntimeAssertionError(canvas_failure(rows, motion=motion, chain=chain) or "")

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
        got = page.evaluate(_script(expr))
        if values is not None and got is not None:
            values.append({"step": idx + 1, "value": _shorten(got)})
        return

    if step.get("hover"):
        page.locator(str(step["hover"])).first.hover(timeout=5000)
        page.wait_for_timeout(50)
        return

    if press := step.get("press"):
        spec = press if isinstance(press, dict) else {"key": press}
        if not spec.get("key"):
            raise StepFormatError(f"press needs a key. {STEP_FORMAT_HELP}")
        if spec.get("selector"):
            page.locator(str(spec["selector"])).first.press(str(spec["key"]), timeout=5000)
        else:
            page.keyboard.press(str(spec["key"]))
        page.wait_for_timeout(50)
        return

    if step.get("drag"):
        _drag(page, step["drag"])
        return

    shown = repr(step)
    if len(shown) > 160:
        shown = shown[:160] + "…"
    raise StepFormatError(f"Unknown runtime step {shown}. {STEP_FORMAT_HELP}")


def _start_coverage(page: Any, workspace: Path) -> Any:
    """Chromium block coverage, read on demand: which code never ran (None if unavailable)."""
    from magent.tools.call_chain import load_scripts, never_ran

    try:
        cdp = page.context.new_cdp_session(page)
        cdp.send("Profiler.enable")
        cdp.send("Profiler.startPreciseCoverage", {"callCount": True, "detailed": True})
    except Exception:  # not Chromium, or the protocol changed: the facts are only a hint
        return None

    def explain(pattern: str) -> str:
        try:
            result = cdp.send("Profiler.takePreciseCoverage").get("result") or []
            return never_ran(load_scripts(workspace, result), pattern)
        except Exception:
            return ""

    return explain


def run_runtime_assertions(
    workspace: Path,
    page: str,
    steps: list[dict[str, Any]],
    *,
    replaced_files: dict[str, Path | None] | None = None,
) -> dict[str, Any]:
    """Load page over local HTTP; run steps; return {success, failures, page}.

    ``replaced_files`` serves other content for some paths (None: missing) without touching disk.
    """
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

    served = ""
    if re.match(r"https?://", page.strip(), re.I):
        from magent.core.background_processes import served_url

        served = served_url(workspace, page) or ""
        if not served:
            return {
                "success": False,
                "passed": False,
                "error": (
                    "Only the url of a running background process can be opened. Start the app with "
                    "run_terminal(background=true) and use the url it returns."
                ),
            }
    try:
        page_rel = served or _normalize_page(workspace, page)
    except RuntimeAssertionError as e:
        return {"success": False, "error": str(e), "passed": False}

    from playwright.sync_api import sync_playwright

    from magent.tools.builtin_web_smoke import _free_port, _serve

    port = _free_port()
    server = _serve(workspace, port, replaced_files)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = served or f"http://127.0.0.1:{port}/{page_rel}"
    js_errors: list[str] = []
    console: list[str] = []
    values: list[dict[str, Any]] = []
    failures: list[str] = []
    steps_run = 0
    format_error = False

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
                coverage = None
                if any(isinstance(s, dict) and set(CANVAS_STEPS) & set(normalize_step(s)) for s in steps):
                    pg.add_init_script(INIT_SCRIPT)
                    coverage = _start_coverage(pg, workspace)
                pg.on("pageerror", lambda err: js_errors.append(str(err)))
                pg.on("console", lambda m: console.append(_shorten(f"{m.type}: {m.text}", 300)))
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
                        _run_step(pg, step, js_errors, i, values, coverage)
                        steps_run = i + 1
                    except StepFormatError as e:
                        failures.append(f"Step {i + 1}: {e}")
                        format_error = True
                        steps_run = i + 1
                        break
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
                        if kind != "Error":
                            raise
                        # Playwright reports an exception thrown by the step's own script this way.
                        failures.append(f"Step {i + 1}: {str(e)[:400]}")
                        steps_run = i + 1
                        break
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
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
    if values:
        out["values"] = values
    if js_errors:
        out["js_errors"] = [e[:300] for e in js_errors[:3]]
    if console:
        out["console"] = console[-20:]
    if failures and format_error:
        out["failures"] = failures
        out["step_format_error"] = True
        out["hint"] = (
            "The page was not judged: a step is malformed. Rewrite the steps in the shapes "
            "listed above and call verify_runtime again; do not edit the page for this."
        )
    elif failures:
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