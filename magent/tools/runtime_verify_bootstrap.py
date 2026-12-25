# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Discover static-page controls and write `.local-agent/runtime-verify.yaml` automatically."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from magent import config
from magent.tools.builtin_web_smoke import _entry_html
from magent.tools.runtime_verify_config import load_runtime_verify_config, runtime_verify_path

_RUNTIME_YAML_REL = ".local-agent/runtime-verify.yaml"

_MAGENT_MANAGED_KEY = "magent_managed"
_SCHEMA_VERSION = 1

_PREVIEW_ID = re.compile(
    r"""(?i)\bid\s*=\s*["']([^"']*(?:preview|gradient|output)[^"']*)["']""",
)
_BTN_ID = re.compile(
    r"""(?is)<button[^>]*\bid\s*=\s*["']([^"']*(?:generate|random|regen|add[-_]?gradient|gradient[-_]?add|new[-_]?gradient|create[-_]?gradient)[^"']*)["']""",
)
_JS_BTN_ID = re.compile(
    r"""(?i)getElementById\s*\(\s*["']([^"']*(?:generate|random|regen|add[-_]?gradient|gradient[-_]?add|new[-_]?gradient)[^"']*)["']\s*\)""",
)
_APP_ID = re.compile(r"""\bid\s*=\s*["'](app|root|main-app)["']""", re.I)
_RANGE_ID = re.compile(
    r"""<input[^>]*\btype\s*=\s*["']range["'][^>]*\bid\s*=\s*["']([^"']+)["']""",
    re.I,
)
_RANGE_ID_ALT = re.compile(
    r"""<input[^>]*\bid\s*=\s*["']([^"']+)["'][^>]*\btype\s*=\s*["']range["']""",
    re.I,
)
_CONTAINER_ID = re.compile(
    r"""(?i)\bid\s*=\s*["']([^"']*(?:colorStops|color-stops|stopsContainer)[^"']*)["']""",
)
_JS_PREVIEW_ID = re.compile(
    r"""(?i)getElementById\s*\(\s*["']([^"']*(?:preview|gradient)[^"']*)["']\s*\)""",
)
_GENERIC_BTN_ID = re.compile(
    r"""(?is)<button[^>]*\bid\s*=\s*["']([^"']+)["']""",
)
_GENERIC_ROLE_BTN = re.compile(
    r"""(?is)<[^>]*\brole\s*=\s*["']button["'][^>]*\bid\s*=\s*["']([^"']+)["']""",
)
_NAV_ANCHOR_ID = re.compile(
    r"""(?is)<a[^>]*\bid\s*=\s*["']([^"']+)["'][^>]*\bhref\s*=\s*["']([^"']+)["']""",
)
_ROLE_TAB = re.compile(
    r"""(?is)<[^>]*\brole\s*=\s*["']tab["'][^>]*\bid\s*=\s*["']([^"']+)["']""",
)
_DASHBOARD_ID = re.compile(
    r"""(?i)\bid\s*=\s*["']([^"']*(?:dashboard|sidebar|content|workspace|shell)[^"']*)["']""",
)
_DANGEROUS_CONTROL = re.compile(
    r"(?i)(?:delete|remove|logout|log\s*out|sign\s*out|unsubscribe|purchase|checkout|"
    r"pay\b|destroy|wipe|clear\s*all|reset\s*all|format\b)"
)


@dataclass
class WebBehaviorDiscovery:
    page: str = "index.html"
    app_root: str | None = None
    preview: str | None = None
    #: The preview is a <canvas>: its picture is pixels, never a CSS background.
    preview_is_canvas: bool = False
    generate_btn: str | None = None
    range_sliders: list[str] = field(default_factory=list)
    stops_container: str | None = None
    #: Range inputs inside stops_container (dynamic DOM — classes from JS templates).
    container_range_selectors: list[str] = field(default_factory=list)
    #: Generic static-page suite (dashboards, landing pages, apps without gradient ids).
    suite_kind: str = "interactive"
    visibility_checks: list[str] = field(default_factory=list)
    safe_clicks: list[str] = field(default_factory=list)

    def has_interactive_widgets(self) -> bool:
        return bool(self.preview or self.generate_btn or self.range_sliders)

    def has_tests(self) -> bool:
        if self.has_interactive_widgets():
            return True
        return bool(self.visibility_checks or self.safe_clicks or self.app_root)


def _read_entry_html(workspace: Path) -> tuple[str, str] | None:
    entry = _entry_html(workspace)
    if entry is None:
        return None
    try:
        text = entry.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    rel = entry.name
    return rel, text


def _pick_preview(html: str, extra_html: str) -> str | None:
    blob = html + "\n" + extra_html
    candidates: list[str] = []
    for m in _PREVIEW_ID.finditer(blob):
        candidates.append(m.group(1))
    for m in _JS_PREVIEW_ID.finditer(blob):
        candidates.append(m.group(1))
    if not candidates:
        return None

    def score(cid: str) -> tuple[int, int]:
        low = cid.lower()
        s = 0
        if "gradient" in low and "preview" in low:
            s += 20
        elif "gradient" in low:
            s += 12
        elif "preview" in low:
            s += 10
        elif "output" in low:
            s += 6
        return (-s, len(cid))

    best = sorted(set(candidates), key=score)[0]
    return f"#{best}"


def _discover_container_range_selectors(
    container: str | None,
    scripts: str,
) -> list[str]:
    """Find sliders rendered inside a container (not in static index.html)."""
    if not container:
        return []
    selectors: list[str] = []
    for m in re.finditer(r"""class\s*=\s*["']([^"']+)["']""", scripts):
        for cls in m.group(1).split():
            low = cls.lower()
            if not cls or cls.startswith("remove-"):
                continue
            if "slider" in low or low.endswith("-range"):
                sel = f"{container} .{cls}"
                if sel not in selectors:
                    selectors.append(sel)
    if not selectors:
        selectors.append(f"{container} input[type=range]")
    return selectors[:4]


def _collect_range_selectors(html: str) -> list[str]:
    ids: list[str] = []
    for pat in (_RANGE_ID, _RANGE_ID_ALT):
        for m in pat.finditer(html):
            ids.append(m.group(1))
    if not ids:
        return []

    def rank(i: str) -> tuple[int, str]:
        low = i.lower()
        if low in ("angle", "gradient-angle"):
            return (0, i)
        if "opacity" in low:
            return (1, i)
        if "stop" in low or "position" in low or "percent" in low:
            return (2, i)
        return (5, i)

    ordered = sorted(dict.fromkeys(ids), key=rank)
    return [f"#{i}" for i in ordered[:6]]


def _read_linked_scripts(workspace: Path, html: str) -> str:
    parts: list[str] = []
    for m in re.finditer(r"""<script[^>]+src\s*=\s*["']([^"']+)["']""", html, re.I):
        rel = m.group(1).split("?")[0]
        if rel.startswith("http"):
            continue
        path = workspace / rel.replace("/", "\\").lstrip("/")
        if path.is_file() and path.suffix.lower() in (".js", ".mjs", ".cjs"):
            try:
                parts.append(path.read_text(encoding="utf-8", errors="replace")[:80_000])
            except OSError:
                pass
    return "\n".join(parts)


def discover_web_behaviors(workspace: Path) -> WebBehaviorDiscovery | None:
    packed = _read_entry_html(workspace)
    if packed is None:
        return None
    page, html = packed
    scripts = _read_linked_scripts(workspace, html)
    disc = WebBehaviorDiscovery(page=page)
    if m := _APP_ID.search(html):
        disc.app_root = f"#{m.group(1)}"
    disc.preview = _pick_preview(html, scripts)
    if disc.preview:
        pid = re.escape(disc.preview[1:])
        disc.preview_is_canvas = bool(
            re.search(rf"""(?is)<canvas\b[^>]*\bid\s*=\s*["']{pid}["']""", html)
        )
    btn_id: str | None = None
    if m := _BTN_ID.search(html):
        btn_id = m.group(1)
    elif m := _JS_BTN_ID.search(scripts):
        btn_id = m.group(1)
    if btn_id:
        disc.generate_btn = f"#{btn_id}"
    disc.range_sliders = _collect_range_selectors(html)
    if m := _CONTAINER_ID.search(html):
        disc.stops_container = f"#{m.group(1)}"
        disc.container_range_selectors = _discover_container_range_selectors(
            disc.stops_container, scripts
        )
    if not disc.has_interactive_widgets():
        _enrich_generic_page_discovery(disc, html)
    return disc


def _safe_control_id(control_id: str) -> bool:
    return bool(control_id.strip()) and not _DANGEROUS_CONTROL.search(control_id)


def _pick_safe_click_targets(html: str) -> list[str]:
    """Ids and simple selectors unlikely to delete data or submit forms."""
    out: list[str] = []
    seen: set[str] = set()

    def add(selector: str) -> None:
        if selector not in seen:
            seen.add(selector)
            out.append(selector)

    for pat in (_GENERIC_BTN_ID, _GENERIC_ROLE_BTN, _ROLE_TAB):
        for m in pat.finditer(html):
            cid = m.group(1)
            if not _safe_control_id(cid):
                continue
            low = html[max(0, m.start() - 120) : m.end() + 40].lower()
            if 'type="submit"' in low or "type='submit'" in low:
                continue
            add(f"#{cid}")
            if len(out) >= 4:
                return out[:4]
    for m in _NAV_ANCHOR_ID.finditer(html):
        cid, href = m.group(1), m.group(2)
        if not _safe_control_id(cid):
            continue
        if href.startswith("http"):
            continue
        add(f"#{cid}")
        if len(out) >= 4:
            break
    return out[:4]


_CLASS_TOKEN_IN_HTML = re.compile(
    r"""(?i)\bclass\s*=\s*["']([^"']+)["']""",
)
_ID_TOKEN_IN_HTML = re.compile(
    r"""\bid\s*=\s*["']([^"']+)["']""",
    re.I,
)


def _html_has_css_class(html: str, class_name: str) -> bool:
    """Whole class token only — avoids .dashboard matching dashboard-container."""
    want = class_name.lower()
    for m in _CLASS_TOKEN_IN_HTML.finditer(html):
        tokens = [t.strip().lower() for t in m.group(1).split() if t.strip()]
        if want in tokens:
            return True
    return False


def _html_has_element_id(html: str, elem_id: str) -> bool:
    want = elem_id.lower()
    for m in _ID_TOKEN_IN_HTML.finditer(html):
        if m.group(1).strip().lower() == want:
            return True
    return False


def _collect_visibility_checks(html: str, disc: WebBehaviorDiscovery) -> list[str]:
    checks: list[str] = []
    if disc.app_root:
        checks.append(disc.app_root)
    lower = html.lower()
    for tag in ("header", "nav", "main", "footer"):
        if f"<{tag}" in lower:
            checks.append(tag)
    for m in _DASHBOARD_ID.finditer(html):
        checks.append(f"#{m.group(1)}")
    for class_name in ("dashboard", "app-shell"):
        if _html_has_css_class(html, class_name):
            checks.append(f".{class_name}")
    for elem_id in ("app", "root"):
        if _html_has_element_id(html, elem_id):
            checks.append(f"#{elem_id}")
    if "[role=main]" in lower or 'role="main"' in lower or "role='main'" in lower:
        checks.append("[role=main]")
    out: list[str] = []
    seen: set[str] = set()
    for sel in checks:
        if sel not in seen:
            seen.add(sel)
            out.append(sel)
    return out[:6]


def _enrich_generic_page_discovery(disc: WebBehaviorDiscovery, html: str) -> None:
    disc.suite_kind = "generic"
    if not disc.app_root:
        if "<main" in html.lower():
            disc.app_root = "main"
        elif re.search(r"""\bid\s*=\s*["']root["']""", html, re.I):
            disc.app_root = "#root"
    disc.visibility_checks = _collect_visibility_checks(html, disc)
    disc.safe_clicks = _pick_safe_click_targets(html)
    if not disc.app_root:
        disc.app_root = disc.visibility_checks[0] if disc.visibility_checks else "body"
    if not disc.visibility_checks:
        disc.visibility_checks = [disc.app_root]


def _build_generic_suite(disc: WebBehaviorDiscovery) -> dict[str, Any]:
    steps: list[dict[str, Any]] = []
    shell = disc.app_root or "body"
    # A body that holds only positioned elements has no height, so it never counts as visible.
    if shell != "body":
        steps.append({"wait_for": shell})
    steps.append({"sleep_ms": 200})
    seen_waits: set[str] = {shell}
    for sel in disc.visibility_checks:
        if sel in seen_waits:
            continue
        seen_waits.add(sel)
        steps.append({"wait_for": sel})
    steps.append(
        {
            "assert_evaluate": {
                "expression": (
                    "() => {"
                    "const body = document.body;"
                    "if (!body) return false;"
                    "const text = (body.innerText || '').replace(/\\s+/g, ' ').trim();"
                    "const shell = body.querySelector('main, header, nav, #app, #root, [role=main]');"
                    "if (text.length >= (shell ? 8 : 20)) return true;"
                    # A game, a drawing app or an icon toolbar shows content without much text.
                    "return [...body.querySelectorAll('canvas, svg, img, video, button, input')]"
                    ".some(el => { const r = el.getBoundingClientRect();"
                    " return r.width >= 8 && r.height >= 8 &&"
                    " getComputedStyle(el).visibility !== 'hidden'; });"
                    "}"
                ),
                "message": "Page should show something: text, a canvas, an image, or a control.",
            }
        }
    )
    for click_sel in disc.safe_clicks[:3]:
        steps.append({"click": click_sel})
        steps.append({"sleep_ms": 250})
    steps.append({"assert_no_js_errors": True})
    when = "*.{js,html,htm,css,scss}"
    label = "shell"
    if disc.safe_clicks:
        label = "shell + clicks"
    elif any(s in ("nav", "header") for s in disc.visibility_checks):
        label = "layout landmarks"
    return {
        "name": f"magent-auto generic ({label})",
        "page": disc.page,
        "when_touched": when,
        "steps": steps,
    }


def _range_bump_eval(selector: str) -> str:
    """JS run in page: nudge a range input and fire input/change."""
    return (
        f"() => {{"
        f"const el = document.querySelector({selector!r});"
        "if (!el) return false;"
        "const min = Number(el.min) || 0;"
        "const max = Number(el.max) || 100;"
        "const step = Number(el.step) || 1;"
        "const cur = Number(el.value);"
        "let next = cur + step * 3;"
        "if (next > max) next = Math.max(min, cur - step * 3);"
        "el.value = String(next);"
        "el.dispatchEvent(new Event('input', { bubbles: true }));"
        "el.dispatchEvent(new Event('change', { bubbles: true }));"
        "return true;"
        "}"
    )


def build_suite_from_discovery(disc: WebBehaviorDiscovery) -> dict[str, Any]:
    if disc.suite_kind == "generic" and not disc.has_interactive_widgets():
        return _build_generic_suite(disc)
    steps: list[dict[str, Any]] = []
    wait = disc.app_root or disc.preview or "body"
    steps.append({"wait_for": wait})
    steps.append({"sleep_ms": 150})

    preview = disc.preview
    style_prop = "backgroundImage"
    if preview and disc.preview_is_canvas:
        steps.append({"assert_canvas_drawn": preview})
        preview = None  # pixel changes after a click are not a computed style
    elif preview:
        steps.append(
            {
                "assert_computed_style": {
                    "selector": preview,
                    "property": style_prop,
                    "not_equals": "none",
                }
            }
        )

    if disc.generate_btn and preview:
        steps.append(
            {
                "assert_style_changed": {
                    "selector": preview,
                    "property": style_prop,
                    "after": {"click": disc.generate_btn},
                    "wait_ms": 120,
                }
            }
        )

    sliders: list[str] = []
    seen: set[str] = set()
    for sel in disc.range_sliders:
        if sel not in seen:
            sliders.append(sel)
            seen.add(sel)
    for sel in disc.container_range_selectors:
        if sel not in seen:
            sliders.append(sel)
            seen.add(sel)
    if not sliders and disc.stops_container:
        fb = f"{disc.stops_container} input[type=range]"
        sliders.append(fb)

    if disc.stops_container and disc.container_range_selectors:
        steps.append({"wait_for": f"{disc.stops_container} input[type=range]", "timeout_ms": 5000})

    for sel in sliders[:5]:
        target = preview or (None if disc.preview_is_canvas else disc.app_root)
        if not target:
            break
        steps.append(
            {
                "assert_style_changed": {
                    "selector": target,
                    "property": style_prop,
                    "after": {"evaluate": _range_bump_eval(sel)},
                    "wait_ms": 150,
                }
            }
        )

    steps.append({"assert_no_js_errors": True})

    when = "*.{js,html,htm,css,scss}"
    name = "magent-auto interactive preview"
    if disc.preview:
        name = f"magent-auto {disc.preview.strip('#')} + controls"
    return {"name": name, "page": disc.page, "when_touched": when, "steps": steps}


def behavioral_verify_wanted(
    user_text: str,
    workspace: Path,
    touched_paths: set[str] | list[str],
) -> bool:
    """Static web workspace + touched HTML/JS/CSS surfaces (not regex intent routing)."""
    _ = user_text
    if not config.RUNTIME_VERIFY_AUTO_BOOTSTRAP:
        return False
    from magent.core.project_profile import ProjectKind, get_project_profile
    from magent.core.turn_integrity import touched_includes_web_surface

    prof = get_project_profile(workspace)
    if prof.kind == ProjectKind.STATIC_WEB and touched_includes_web_surface(touched_paths):
        return True
    return False


def _should_refresh_managed(
    workspace: Path,
    touched_paths: set[str],
    *,
    force: bool,
) -> bool:
    if force:
        return True
    if not runtime_verify_path(workspace).is_file():
        return True
    interesting = {p.replace("\\", "/") for p in touched_paths}
    for rel in interesting:
        low = rel.lower()
        if low.endswith((".html", ".htm", ".js", ".mjs", ".cjs", ".css", ".scss")):
            return True
    return False


def ensure_runtime_verify_yaml(
    workspace: Path,
    *,
    user_text: str = "",
    touched_paths: set[str] | list[str] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """
    Create or refresh magent-managed runtime-verify.yaml from index.html/JS discovery.
    Leaves user-owned files (magent_managed: false) unchanged.
    """
    touched = {p.replace("\\", "/") for p in (touched_paths or [])}
    if not config.RUNTIME_VERIFY_AUTO_BOOTSTRAP:
        return {"success": True, "action": "skip", "reason": "disabled"}
    if not _entry_html(workspace):
        return {"success": True, "action": "skip", "reason": "no_index_html"}

    existing = load_runtime_verify_config(workspace)
    if existing and existing.get(_MAGENT_MANAGED_KEY) is False:
        return {"success": True, "action": "skip", "reason": "user_owned"}

    if not force and not behavioral_verify_wanted(user_text, workspace, touched):
        return {"success": True, "action": "skip", "reason": "not_repair_turn"}

    if existing and not _should_refresh_managed(workspace, touched, force=force):
        return {"success": True, "action": "keep", "path": _RUNTIME_YAML_REL}

    disc = discover_web_behaviors(workspace)
    if not disc or not disc.has_tests():
        return {"success": True, "action": "skip", "reason": "nothing_to_test"}

    suite = build_suite_from_discovery(disc)
    payload: dict[str, Any] = {
        _MAGENT_MANAGED_KEY: True,
        "magent_schema": _SCHEMA_VERSION,
        "comment": (
            "Auto-generated by mAgent from index.html — behavioral checks at turn end. "
            "Set magent_managed: false to edit by hand without overwrite."
        ),
        "suites": [suite],
    }
    out_path = runtime_verify_path(workspace)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    header = "# Managed by mAgent runtime bootstrap — see docs/RUNTIME_VERIFY.md\n"
    body = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
    text = header + body
    existed = out_path.is_file()
    try:
        out_path.write_text(text, encoding="utf-8", newline="\n")
    except OSError as e:
        return {"success": False, "error": str(e)}
    action = "updated" if existed else "created"
    return {
        "success": True,
        "action": action,
        "path": _RUNTIME_YAML_REL,
        "suite_name": suite["name"],
        "steps": len(suite.get("steps") or []),
        "discovery": {
            "suite_kind": disc.suite_kind,
            "preview": disc.preview,
            "generate_btn": disc.generate_btn,
            "range_sliders": disc.range_sliders,
            "container_range_selectors": disc.container_range_selectors,
            "visibility_checks": disc.visibility_checks,
            "safe_clicks": disc.safe_clicks,
        },
    }


def tool_ensure_runtime_verify(
    workspace: Path,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Agent tool: (re)build `.local-agent/runtime-verify.yaml` from the static site."""
    return ensure_runtime_verify_yaml(workspace, force=force, touched_paths={"index.html"})


def doctor_auto_runtime_lines(workspace: Path) -> list[str]:
    if not config.RUNTIME_VERIFY_AUTO_BOOTSTRAP:
        return ["runtime-verify auto-bootstrap: off (MAGENT_RUNTIME_VERIFY_AUTO_BOOTSTRAP)"]
    path = runtime_verify_path(workspace)
    if path.is_file():
        cfg = load_runtime_verify_config(workspace) or {}
        managed = cfg.get(_MAGENT_MANAGED_KEY)
        tag = "magent-managed" if managed else "custom"
        return [f"runtime-verify auto-bootstrap: on — {tag} yaml present"]
    if _entry_html(workspace) is None:
        return ["runtime-verify auto-bootstrap: on — no index.html to scan"]
    disc = discover_web_behaviors(workspace)
    if disc and disc.has_tests():
        kind = "interactive" if disc.has_interactive_widgets() else "generic"
        return [
            f"runtime-verify auto-bootstrap: on — will write {kind} yaml on next web edit turn"
        ]
    return ["runtime-verify auto-bootstrap: on — index.html present but no discoverable UI checks"]