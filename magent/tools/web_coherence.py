# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import re
from pathlib import Path

from magent.security.workspace_guard import resolve_in_workspace
from magent.tools.css_form_controls import lint_css_form_controls

_WEB_EXT = frozenset({".html", ".htm", ".js", ".mjs", ".css", ".scss"})
_LOCAL_ASSET = re.compile(
    r"""(?:src|href)\s*=\s*["']([^"']+\.(?:js|mjs|cjs|css|scss))["']""",
    re.I,
)
_JS_CLASS = re.compile(
    r"""classList\.(?:add|toggle|remove)\s*\(\s*['"]([\w-]+)['"]""",
    re.I,
)
_JS_ID = re.compile(r"""getElementById\s*\(\s*['"]([\w-]+)['"]""", re.I)
_HTML_ID = re.compile(r"""\bid\s*=\s*["']([\w-]+)["']""", re.I)
_SCRIPT_SRC = re.compile(
    r"""<script\b[^>]*\bsrc\s*=\s*["']([^"']+)["']""",
    re.I,
)
_CSS_VAR_HEX = re.compile(
    r"""(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{3,8})\s*;""",
)
_COLOR_BG_VAR = re.compile(
    r"""--color-bg\s*:\s*var\(\s*(--[\w-]+)\s*\)""",
    re.I,
)


def local_asset_hrefs(html_text: str) -> list[str]:
    """Relative .css/.js paths from href/src in HTML (deduped, order preserved)."""
    out: list[str] = []
    seen: set[str] = set()
    for m in _LOCAL_ASSET.finditer(html_text):
        rel = m.group(1).split("?")[0].strip().replace("\\", "/")
        if rel.startswith(("http://", "https://", "//", "data:")):
            continue
        if rel not in seen:
            seen.add(rel)
            out.append(rel)
    return out


def find_missing_local_assets(workspace: Path, html_paths: list[str]) -> list[str]:
    """Local linked assets referenced in HTML that are not yet files on disk."""
    missing: list[str] = []
    seen: set[str] = set()
    for path in html_paths:
        if Path(path).suffix.lower() not in (".html", ".htm"):
            continue
        try:
            target = resolve_in_workspace(workspace, path)
            text = target.read_text(encoding="utf-8", errors="replace")
        except (OSError, PermissionError):
            continue
        for rel in local_asset_hrefs(text):
            if rel in seen:
                continue
            seen.add(rel)
            try:
                asset = resolve_in_workspace(workspace, rel)
            except PermissionError:
                continue
            if not asset.is_file():
                missing.append(rel)
    return missing


def expand_web_related_paths(workspace: Path, paths: list[str]) -> set[str]:
    """When HTML is touched, also check linked local JS/CSS (theme bugs span files)."""
    out = {p.replace("\\", "/") for p in paths}
    for path in list(out):
        if Path(path).suffix.lower() not in (".html", ".htm"):
            continue
        try:
            target = resolve_in_workspace(workspace, path)
            text = target.read_text(encoding="utf-8", errors="replace")
        except (OSError, PermissionError):
            continue
        for m in _LOCAL_ASSET.finditer(text):
            rel = m.group(1).split("?")[0].strip()
            if rel.startswith(("http://", "https://", "//", "data:")):
                continue
            out.add(rel.replace("\\", "/"))
    return {p for p in out if Path(p).suffix.lower() in _WEB_EXT}


def _read_workspace_text(workspace: Path, rel: str) -> str | None:
    try:
        return resolve_in_workspace(workspace, rel).read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError):
        return None


def _parse_hex_color(value: str) -> tuple[int, int, int] | None:
    v = value.strip().lower()
    if not v.startswith("#"):
        return None
    h = v[1:]
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) not in (6, 8):
        return None
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return None


def _is_light_hex(hex_color: str) -> bool:
    rgb = _parse_hex_color(hex_color)
    if rgb is None:
        return False
    return sum(rgb) / 3.0 > 200.0


def _body_dark_mode_block_bodies(css: str) -> list[str]:
    """Extract declaration bodies for each body.dark-mode { ... } block."""
    bodies: list[str] = []
    for m in re.finditer(r"body\.dark-mode\s*\{", css, re.I):
        i = m.end()
        depth = 1
        start = i
        while i < len(css) and depth > 0:
            ch = css[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    bodies.append(css[start:i])
                    break
            i += 1
    return bodies


def lint_css_theme_structure(css: str, path: str = "styles.css") -> list[str]:
    """Static checks for theme toggle CSS (duplicate blocks, inverted tokens)."""
    issues: list[str] = []
    bodies = _body_dark_mode_block_bodies(css)
    if not bodies:
        return issues
    if len(bodies) > 1:
        issues.append(
            f"{path}: {len(bodies)} body.dark-mode {{ }} blocks — merge to one block with "
            "explicit background-color and --color-bg (later rules may keep the page light)."
        )
    for body_text in bodies:
        var_hex: dict[str, str] = {}
        for m in _CSS_VAR_HEX.finditer(body_text):
            var_hex[m.group(1).lower()] = m.group(2)
        for m in _COLOR_BG_VAR.finditer(body_text):
            ref = m.group(1).lower()
            target = var_hex.get(ref)
            if target and _is_light_hex(target):
                issues.append(
                    f"{path}: body.dark-mode sets --color-bg to var({ref}) but that token "
                    f"resolves to a light color ({target}) — background will not look dark."
                )
        for var_name, hex_val in var_hex.items():
            if "gray-900" in var_name or var_name.endswith("-bg"):
                if _is_light_hex(hex_val) and (
                    "--color-bg" in body_text.lower() or "background-color" in body_text.lower()
                ):
                    issues.append(
                        f"{path}: body.dark-mode declares {var_name}: {hex_val} (light) while "
                        "setting background tokens — smoke toggle will not change computed background."
                    )
        if len(bodies) == 1 and (
            "background-color" not in body_text.lower() and "--color-bg" not in body_text.lower()
        ):
            issues.append(
                f"{path}: body.dark-mode has no background-color or --color-bg — "
                "add explicit dark values (not only nested gray variables)."
            )
    return issues[:6]


def theme_css_issues_for_workspace(workspace: Path) -> list[str]:
    """Lint linked CSS from index.html for common theme-toggle mistakes."""
    index = workspace / "index.html"
    if not index.is_file():
        return []
    try:
        html = index.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    issues: list[str] = []
    for rel in local_asset_hrefs(html):
        if Path(rel).suffix.lower() not in (".css", ".scss"):
            continue
        try:
            target = resolve_in_workspace(workspace, rel)
            css = target.read_text(encoding="utf-8", errors="replace")
        except (OSError, PermissionError):
            continue
        issues.extend(lint_css_theme_structure(css, rel))
    return issues[:8]


def theme_smoke_nudge_lines(workspace: Path) -> list[str]:
    """Actionable steps for the model when browser theme smoke fails."""
    css_links = []
    index = workspace / "index.html"
    if index.is_file():
        try:
            html = index.read_text(encoding="utf-8", errors="replace")
            css_links = [
                p for p in local_asset_hrefs(html) if Path(p).suffix.lower() in (".css", ".scss")
            ]
        except OSError:
            pass
    lines = [
        "Theme smoke fix plan (follow in order):",
        "1. read_file each linked CSS file before edit_file (required for read-before-edit).",
        "2. read_file any JS you already wrote this turn before editing it again.",
        "3. Keep one body.dark-mode { } block; set explicit background-color and --color-bg to dark hex values.",
        "4. Light mode (default body): #theme-toggle needs visible color AND/OR background — "
        "often color:#fff on a white button/page (1:1). Use dark icon/text on the light page "
        "(e.g. color on #theme-toggle, or background on #theme-toggle distinct from page).",
    ]
    if css_links:
        lines.append(f"   Linked CSS: {', '.join(css_links)}")
    for hint in theme_css_issues_for_workspace(workspace)[:5]:
        lines.append(f"   • {hint}")
    return lines


def format_theme_background_unchanged_smoke_error(workspace: Path) -> str:
    """Playwright failure when class toggles but computed background is unchanged."""
    base = (
        "Theme toggle: body.dark-mode is set but computed background did not change — "
        "fix CSS variables or duplicate body.dark-mode blocks (not more JS)."
    )
    hints = theme_css_issues_for_workspace(workspace)
    if hints:
        return f"{base} Hints: {' | '.join(hints[:3])}"
    return (
        f"{base} read_file linked CSS; add body.dark-mode {{ background-color: <dark>; --color-bg: <dark>; }}."
    )


def _css_defines_class(css: str, class_name: str) -> bool:
    if re.search(rf"\.{re.escape(class_name)}\b", css):
        return True
    if re.search(rf"body\.{re.escape(class_name)}\b", css):
        return True
    if re.search(rf"html\.{re.escape(class_name)}\b", css):
        return True
    return False


def lint_web_coherence(
    *,
    html_parts: list[tuple[str, str]],
    js_parts: list[tuple[str, str]],
    css_parts: list[tuple[str, str]],
) -> list[str]:
    issues: list[str] = []
    all_js = "\n".join(t for _, t in js_parts)
    all_css = "\n".join(t for _, t in css_parts)
    all_html = "\n".join(t for _, t in html_parts)

    for m in _JS_CLASS.finditer(all_js):
        cls = m.group(1)
        if all_css and not _css_defines_class(all_css, cls):
            issues.append(
                f"JS uses classList with '{cls}' but CSS has no .{cls} or body.{cls} rule "
                f"(toggle will not change appearance)."
            )

    html_ids = set(_HTML_ID.findall(all_html))
    for m in _JS_ID.finditer(all_js):
        el_id = m.group(1)
        if html_ids and el_id not in html_ids:
            issues.append(f"JS getElementById('{el_id}') but no matching id= in HTML.")

    for path, html in html_parts:
        low = html.lower()
        if low.count("</body>") > 1:
            issues.append(f"{path}: multiple </body> tags (invalid document).")
        if low.count("</html>") > 1:
            issues.append(f"{path}: multiple </html> tags (invalid document).")
        script_srcs = [
            m.group(1).split("?")[0].strip().replace("\\", "/")
            for m in _SCRIPT_SRC.finditer(html)
        ]
        if len(script_srcs) > len(set(script_srcs)):
            issues.append(f"{path}: duplicate <script src=…> inclusion.")

    if html_parts and all_js:
        combined_html = all_html.lower()
        if "theme-toggle" in combined_html or "#theme-toggle" in all_js:
            if "getelementbyid" in all_js.lower() and "theme-toggle" in all_js:
                needs_icons = (
                    "sun-icon" in all_js
                    or "moon-icon" in all_js
                    or ".sun-icon" in all_js
                    or ".moon-icon" in all_js
                )
                has_icons = "sun-icon" in combined_html and "moon-icon" in combined_html
                if needs_icons and not has_icons:
                    issues.append(
                        "Theme toggle JS expects .sun-icon and .moon-icon in HTML; "
                        "the button or icons are missing — toggle listener will not attach."
                    )
            if "#theme-toggle" in combined_html and "theme-toggle" not in all_js:
                issues.append(
                    "HTML has #theme-toggle but no JS references it — wire click in the loaded script file."
                )
            if re.search(r"""classList\.(?:add|toggle)\s*\(\s*['"]dark-mode['"]""", all_js, re.I):
                for path, css in css_parts:
                    issues.extend(lint_css_theme_structure(css, path))

    for path, css in css_parts:
        issues.extend(lint_css_form_controls(css, path))

    return issues[:18]


def web_coherence_checks(workspace: Path, paths: list[str]) -> list[dict]:
    """Bundle-level checks for static HTML/CSS/JS. Returns failure dicts for the syntax gate."""
    expanded = expand_web_related_paths(workspace, paths)
    if not expanded:
        return []

    html_parts: list[tuple[str, str]] = []
    js_parts: list[tuple[str, str]] = []
    css_parts: list[tuple[str, str]] = []

    for rel in sorted(expanded):
        text = _read_workspace_text(workspace, rel)
        if text is None:
            continue
        ext = Path(rel).suffix.lower()
        if ext in (".html", ".htm"):
            html_parts.append((rel, text))
        elif ext in (".js", ".mjs", ".cjs"):
            js_parts.append((rel, text))
        elif ext in (".css", ".scss"):
            css_parts.append((rel, text))

    if not html_parts and not js_parts:
        return []

    issues = lint_web_coherence(
        html_parts=html_parts, js_parts=js_parts, css_parts=css_parts
    )
    if not issues:
        return []
    return [
        {
            "path": "web (HTML+CSS+JS)",
            "language": "web",
            "error": "; ".join(issues[:5]),
            "errors": issues,
        }
    ]
