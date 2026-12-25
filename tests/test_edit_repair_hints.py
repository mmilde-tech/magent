from __future__ import annotations

from magent.core.edit_repair_hints import repair_pattern_hints


def test_nullable_ts_field_hint() -> None:
    src = """
export type Profile = { avatarUrl: string | null };
export function f(p: Profile) {
  return p.avatarUrl.length > 0 ? "x" : "";
}
"""
    hints = repair_pattern_hints("profile.ts", src)
    assert any("nullable" in h.lower() for h in hints)


def test_delegation_target_hint() -> None:
    src = 'const i = event.target.getAttribute("data-index");'
    hints = repair_pattern_hints("app.js", src)
    assert any("closest" in h for h in hints)


def test_css_shared_subtitle_hint() -> None:
    css = ".card .subtitle { color: blue; font-size: 0.9rem; }"
    hints = repair_pattern_hints("styles.css", css)
    assert any(".title" in h for h in hints)