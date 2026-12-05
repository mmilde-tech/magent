# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Non-AI contrast checks for built-in web smoke (every workspace).

Policy:
- Walk ancestors for a solid background-color, or parse CSS gradient stops.
- Use the **darkest** gradient stop as a conservative bg estimate (avoids false
  FAIL when text sits on a gradient band but an ancestor panel is white).
- If background is not measurable (e.g. url(...) photos), **skip** — no FAIL.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# Runs in the browser via page.evaluate
CONTRAST_AUDIT_JS = """
() => {
  function parseRgb(css) {
    if (!css || css === 'transparent') return null;
    const s = String(css).trim();
    const ra = s.match(/rgba\\(\\s*(\\d+)\\s*,\\s*(\\d+)\\s*,\\s*(\\d+)\\s*,\\s*([\\d.]+)\\s*\\)/);
    if (ra) {
      const a = parseFloat(ra[4]);
      if (a < 0.08) return null;
      return [+ra[1], +ra[2], +ra[3]];
    }
    const m = s.match(/rgb\\(\\s*(\\d+)\\s*,\\s*(\\d+)\\s*,\\s*(\\d+)\\s*\\)/);
    if (!m) return null;
    return [+m[1], +m[2], +m[3]];
  }
  function lum(r, g, b) {
    const chan = [r, g, b].map((c) => {
      c /= 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * chan[0] + 0.7152 * chan[1] + 0.0722 * chan[2];
  }
  function contrastRatio(fgCss, bgCss) {
    const fg = parseRgb(fgCss);
    const bg = parseRgb(bgCss);
    if (!fg || !bg) return null;
    const L1 = lum(fg[0], fg[1], fg[2]);
    const L2 = lum(bg[0], bg[1], bg[2]);
    const lighter = Math.max(L1, L2);
    const darker = Math.min(L1, L2);
    return (lighter + 0.05) / (darker + 0.05);
  }
  function hexToRgb(hex) {
    let h = String(hex).replace('#', '');
    if (h.length === 3) {
      h = h.split('').map((c) => c + c).join('');
    }
    if (h.length < 6) return null;
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  function darkestRgbFromGradient(cssImage) {
    if (!cssImage || cssImage === 'none') return null;
    const s = String(cssImage);
    const hexes = s.match(/#[0-9a-fA-F]{3,8}/g) || [];
    const candidates = [];
    for (const hex of hexes) {
      const rgb = hexToRgb(hex);
      if (rgb) candidates.push(rgb);
    }
    const rgbCalls = s.match(/rgba?\\([^)]+\\)/gi) || [];
    for (const chunk of rgbCalls) {
      const p = parseRgb(chunk);
      if (p) candidates.push(p);
    }
    if (!candidates.length) return null;
    let darkest = candidates[0];
    let minL = lum(darkest[0], darkest[1], darkest[2]);
    for (const c of candidates.slice(1)) {
      const L = lum(c[0], c[1], c[2]);
      if (L < minL) {
        minL = L;
        darkest = c;
      }
    }
    return `rgb(${darkest[0]}, ${darkest[1]}, ${darkest[2]})`;
  }
  /** Solid bg or darkest gradient stop; null = skip (unmeasurable). */
  function backgroundForContrast(el) {
    const fg = getComputedStyle(el).color;
    let node = el;
    while (node && node !== document.documentElement) {
      const cs = getComputedStyle(node);
      const bi = cs.backgroundImage;
      if (bi && bi !== 'none') {
        const g = darkestRgbFromGradient(bi);
        if (g) return { fg, bg: g, estimated: true };
        return { skip: true, reason: 'background image not parseable' };
      }
      const solid = parseRgb(cs.backgroundColor);
      if (solid) return { fg, bg: cs.backgroundColor, estimated: false };
      node = node.parentElement;
    }
    const bcs = getComputedStyle(document.body);
    if (bcs.backgroundImage && bcs.backgroundImage !== 'none') {
      const g = darkestRgbFromGradient(bcs.backgroundImage);
      if (g) return { fg, bg: g, estimated: true };
      return { skip: true, reason: 'background image not parseable' };
    }
    return { fg, bg: bcs.backgroundColor, estimated: false };
  }
  function resolveBackgroundColor(el) {
    const cs = getComputedStyle(el);
    const solid = parseRgb(cs.backgroundColor);
    if (solid) return { bg: cs.backgroundColor, estimated: false };
    const bi = cs.backgroundImage;
    if (bi && bi !== 'none') {
      const g = darkestRgbFromGradient(bi);
      if (g) return { bg: g, estimated: true };
    }
    return null;
  }
  const checks = [
    { sel: 'body', label: 'page text', min: 3.0 },
    { sel: 'h1', label: 'main heading', min: 3.0 },
    { sel: '#theme-toggle', label: 'theme toggle', min: 2.5 },
    { sel: '.card-text', label: 'card text', min: 3.0 },
    { sel: '.primary-btn', label: 'primary button', min: 3.0 },
    { sel: '.secondary-btn', label: 'secondary button', min: 3.0 },
  ];
  const issues = [];
  const skipped = [];
  const bodyPair = backgroundForContrast(document.body);
  const bodyBg = bodyPair && !bodyPair.skip ? bodyPair.bg : null;
  for (const spec of checks) {
    const el = document.querySelector(spec.sel);
    if (!el) continue;
    const cs = getComputedStyle(el);
    let fg = cs.color;
    let bg = cs.backgroundColor;
    let estimated = false;
    if (spec.sel === 'body') {
      const pair = backgroundForContrast(document.body);
      if (pair && pair.skip) {
        skipped.push({ selector: spec.sel, label: spec.label, reason: pair.reason });
        continue;
      }
      fg = pair.fg;
      bg = pair.bg;
      estimated = Boolean(pair.estimated);
    } else if (
      spec.sel === 'h1' ||
      spec.sel === '#theme-toggle' ||
      spec.sel === '.card-text'
    ) {
      const pair = backgroundForContrast(el);
      if (pair && pair.skip) {
        skipped.push({ selector: spec.sel, label: spec.label, reason: pair.reason });
        continue;
      }
      fg = pair.fg;
      bg = pair.bg;
      estimated = Boolean(pair.estimated);
    } else {
      fg = cs.color;
      const parsed = parseRgb(bg);
      if (!parsed) {
        const pair = backgroundForContrast(el);
        if (pair && pair.skip) {
          skipped.push({ selector: spec.sel, label: spec.label, reason: pair.reason });
          continue;
        }
        fg = pair.fg;
        bg = pair.bg;
        estimated = Boolean(pair.estimated);
      }
    }
    const ratio = contrastRatio(fg, bg);
    if (ratio === null) continue;
    if (ratio < spec.min) {
      issues.push({
        selector: spec.sel,
        label: spec.label,
        ratio: Math.round(ratio * 100) / 100,
        min: spec.min,
        fg,
        bg,
        estimated,
      });
    }
  }
  const card = document.querySelector('.card');
  if (card) {
    if (!bodyBg) {
      skipped.push({
        selector: '.card',
        label: 'card vs page background',
        reason: 'page background not measurable',
      });
    } else {
      const cardResolved = resolveBackgroundColor(card);
      if (!cardResolved) {
        skipped.push({
          selector: '.card',
          label: 'card vs page background',
          reason: 'card background not measurable',
        });
      } else {
        const bodyRatio = contrastRatio(cardResolved.bg, bodyBg);
        if (bodyRatio !== null && bodyRatio < 1.15) {
          issues.push({
            selector: '.card',
            label: 'card vs page background',
            ratio: Math.round(bodyRatio * 100) / 100,
            min: 1.15,
            fg: cardResolved.bg,
            bg: bodyBg,
            estimated: cardResolved.estimated,
          });
        }
      }
    }
  }
  return { issues, skipped };
}
"""


@dataclass
class ContrastAuditResult:
  failures: list[str] = field(default_factory=list)
  skipped: list[dict[str, Any]] = field(default_factory=list)


def parse_css_rgb(color: str) -> tuple[int, int, int] | None:
    if not color or color == "transparent":
        return None
    s = color.strip()
    ra = re.match(
        r"rgba\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)",
        s,
        re.I,
    )
    if ra:
        if float(ra.group(4)) < 0.08:
            return None
        return int(ra.group(1)), int(ra.group(2)), int(ra.group(3))
    m = re.match(r"rgb\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", s, re.I)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def relative_luminance(r: int, g: int, b: int) -> float:
    def channel(c: int) -> float:
        x = c / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(fg: str, bg: str) -> float | None:
    """WCAG contrast ratio for two CSS rgb/rgba strings."""
    f = parse_css_rgb(fg)
    b = parse_css_rgb(bg)
    if not f or not b:
        return None
    l1 = relative_luminance(*f)
    l2 = relative_luminance(*b)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


_TRANSPARENT_BLACK_BG = re.compile(
    r"rgba\s*\(\s*0\s*,\s*0\s*,\s*0\s*,\s*0(?:\.0+)?\s*\)",
    re.I,
)


def contrast_issue_fix_hint(item: dict[str, Any]) -> str:
    """Short, actionable hint for the model (not shown in older magent builds)."""
    sel = str(item.get("selector", ""))
    fg = str(item.get("fg", ""))
    if sel == "h1" and ("0, 0, 0" in fg or "0,0,0" in fg):
        return (
            "Hint: set h1 color to var(--text-primary) or inherit; remove hardcoded #000000."
        )
    if sel == "#theme-toggle":
        return "Hint: set #theme-toggle { color: var(--text-primary); } for light and dark."
    if _TRANSPARENT_BLACK_BG.search(str(item.get("bg", ""))):
        return (
            "Hint: smoke treated a transparent background as black (fixed in recent mAgent); "
            "if this persists, set an explicit color on the text selector."
        )
    return ""


def format_contrast_skipped(item: dict[str, Any], *, theme: str) -> str:
    label = item.get("label") or item.get("selector", "?")
    sel = item.get("selector", "?")
    reason = item.get("reason", "not measurable")
    return (
        f"Contrast ({theme}): {label} ({sel}) — not measured ({reason}); "
        "not counted as failure"
    )


def contrast_skipped_for_report(items: list[dict[str, Any]], *, theme: str, page: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items:
        name = f"contrast ({theme}): {item.get('selector', '?')}"
        out.append(
            {
                "name": name,
                "reason": format_contrast_skipped(item, theme=theme),
                "page": page,
            }
        )
    return out


def format_contrast_issues(raw: list[dict[str, Any]], *, theme: str) -> list[str]:
    out: list[str] = []
    for item in raw:
        sel = item.get("selector", "?")
        label = item.get("label", sel)
        ratio = item.get("ratio", 0)
        need = item.get("min", 3)
        fg = item.get("fg", "")
        bg = item.get("bg", "")
        eff = " (effective bg behind text; transparent on the element is OK)" if sel in (
            "h1",
            "#theme-toggle",
            ".card-text",
        ) else ""
        grad = (
            " (bg = darkest gradient stop — conservative estimate)"
            if item.get("estimated")
            else ""
        )
        line = (
            f"Contrast ({theme}): {label} ({sel}) ratio {ratio}:1 < {need}:1 "
            f"(fg {fg}, bg {bg}){eff}{grad} — adjust color on {sel}, not body background unless listed"
        )
        hint = contrast_issue_fix_hint(item)
        if hint:
            line += f" — {hint}"
        out.append(line)
    return out


def audit_page_contrast(page: Any, *, theme: str) -> ContrastAuditResult:
    try:
        raw = page.evaluate(CONTRAST_AUDIT_JS)
    except Exception as exc:
        return ContrastAuditResult(
            failures=[f"Contrast audit failed ({theme}): {exc!s}"[:300]],
        )
    if isinstance(raw, list):
        issues = raw
        skipped: list[dict[str, Any]] = []
    elif isinstance(raw, dict):
        issues = raw.get("issues") if isinstance(raw.get("issues"), list) else []
        skipped = raw.get("skipped") if isinstance(raw.get("skipped"), list) else []
    else:
        return ContrastAuditResult()
    return ContrastAuditResult(
        failures=format_contrast_issues(issues, theme=theme),
        skipped=skipped,
    )