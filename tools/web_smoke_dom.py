# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Browser-side layout checks after HTML edits (structure vs CSS flex/grid)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Page

# Detect flex/grid containers whose homogeneous children also appear as following
# siblings (classic broken markup: container closed too early).
FLEX_ORPHAN_AUDIT_JS = """
() => {
  const BLOCK = new Set([
    'SECTION', 'HEADER', 'FOOTER', 'MAIN', 'NAV', 'ARTICLE', 'ASIDE', 'FORM'
  ]);
  const issues = [];
  for (const container of document.querySelectorAll('*')) {
    const cs = getComputedStyle(container);
    const disp = cs.display;
    if (disp !== 'flex' && disp !== 'grid' && disp !== 'inline-flex') continue;
    if (container.children.length < 1) continue;
    const ref = container.children[0];
    const refTag = ref.tagName;
    const refClass = (ref.className && typeof ref.className === 'string')
      ? ref.className.trim().split(/\\s+/).filter(Boolean)[0]
      : '';
    if (!refClass) continue;
    let sib = container.nextElementSibling;
    while (sib) {
      if (BLOCK.has(sib.tagName)) break;
      const sibClass = (sib.className && typeof sib.className === 'string')
        ? sib.className.trim().split(/\\s+/).filter(Boolean)[0]
        : '';
      if (sib.tagName === refTag && sibClass === refClass) {
        const label = container.id
          ? '#' + container.id
          : (container.className && String(container.className).trim())
            ? '.' + String(container.className).trim().split(/\\s+/)[0]
            : container.tagName.toLowerCase();
        issues.push(
          'Layout: <' + refTag.toLowerCase() + ' class=\"' + refClass
          + '\"> follows flex/grid container ' + label
          + ' as a sibling (likely missing wrapper or early </div> in HTML).'
        );
        break;
      }
      sib = sib.nextElementSibling;
    }
  }
  return issues;
}
"""


def audit_flex_orphan_siblings(page: Page) -> list[str]:
    try:
        raw = page.evaluate(FLEX_ORPHAN_AUDIT_JS)
    except Exception as exc:
        return [f"DOM layout audit failed: {exc!s}"[:500]]
    if not raw:
        return []
    if not isinstance(raw, list):
        return [f"DOM layout audit returned unexpected data: {raw!r}"[:200]]
    return [str(item)[:500] for item in raw if item]