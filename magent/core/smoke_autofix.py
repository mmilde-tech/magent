# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Deterministic CSS patches before LLM smoke-fix loops — safe, auditable edits."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Any

from magent import config
from magent.security.backups import BackupStore
from magent.tools.builtin_web_smoke import run_builtin_web_smoke_now
from magent.tools.project_verify import VerifyGateReport

from magent.core.intent_signals import SMOKE_FIX_PASS_PREFIX

_H1_BLACK = re.compile(r"(?is)((?:[^{}\n]*h1[^{]*\{)(.*?)(\}))")
_H1_COLOR_BLACK = re.compile(
    r"(?i)color\s*:\s*(?:#000(?:000)?|black)\s*;",
)
_BODY_FIXED_BG = re.compile(
    r"(?is)(body\s*\{[^}]*?)background(?:-color)?\s*:\s*#f1f5f9\s*;",
)


def _css_files(workspace: Path, touched: set[str] | None = None) -> list[Path]:
    ws = workspace.expanduser().resolve()
    found: list[Path] = []
    prefer = ("styles.css", "style.css", "site.css", "main.css")
    for name in prefer:
        p = ws / name
        if p.is_file():
            found.append(p)
    if touched:
        for rel in touched:
            if PurePosixPath(rel).suffix.lower() == ".css":  # type: ignore[name-defined]
                p = ws / rel.replace("\\", "/")
                if p.is_file() and p not in found:
                    found.append(p)
    if not found:
        for p in sorted(ws.glob("*.css"))[:6]:
            if p.is_file():
                found.append(p)
    return found


def _failure_texts(report: VerifyGateReport) -> str:
    parts: list[str] = []
    for item in report.failures:
        err = item.get("error") or item.get("name") or ""
        parts.append(str(err))
    return "\n".join(parts).lower()


def patch_css_for_smoke_hints(workspace: Path, failure_blob: str) -> list[str]:
    """Return workspace-relative paths that were patched on disk."""
    if not config.BUILTIN_WEB_SMOKE_AUTOFIX:
        return []
    low = failure_blob.lower()
    need_h1 = "main heading" in low or "(h1)" in low or " h1 " in low
    need_body = "background did not change" in low or "page text" in low
    need_theme_btn = "theme toggle" in low or "#theme-toggle" in low
    if not (need_h1 or need_body or need_theme_btn):
        return []

    ws = workspace.expanduser().resolve()
    backups = BackupStore(ws)
    changed: list[str] = []

    for path in _css_files(ws, None):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        original = text

        if need_h1:

            def _h1_repl(m: re.Match[str]) -> str:
                head, body, tail = m.group(1), m.group(2), m.group(3)
                if not _H1_COLOR_BLACK.search(body):
                    return m.group(0)
                body = _H1_COLOR_BLACK.sub("color: var(--text-primary);", body)
                return head + body + tail

            text = _H1_BLACK.sub(_h1_repl, text)

        if need_body and ":root" in text and "--bg-primary" in text:
            text = _BODY_FIXED_BG.sub(
                r"\1background-color: var(--bg-primary);",
                text,
                count=1,
            )

        if need_theme_btn and "#theme-toggle" not in text:
            pass  # no generic inject — model must add markup
        elif need_theme_btn:
            if ".theme-toggle" in text or "#theme-toggle" in text:
                if not re.search(r"#theme-toggle\s*\{[^}]*color\s*:", text, re.I):
                    text = re.sub(
                        r"(#theme-toggle\s*\{)",
                        r"\1\n    color: var(--text-primary);",
                        text,
                        count=1,
                        flags=re.I,
                    )

        if text != original:
            rel = path.relative_to(ws).as_posix()
            backups.backup_before_write(path, rel, "smoke_autofix")
            path.write_text(text, encoding="utf-8")
            changed.append(rel)
    return changed


def apply_autofix_for_smoke_report(
    workspace: Path,
    report: VerifyGateReport,
) -> list[str]:
    blob = _failure_texts(report)
    return patch_css_for_smoke_hints(workspace, blob)


def build_smoke_fixup_user_message(
    workspace: Path,
    *,
    extra_note: str = "",
) -> str:
    smoke_user = f"{SMOKE_FIX_PASS_PREFIX}\n/smokefix"
    report = run_builtin_web_smoke_now(
        workspace,
        skip_if_unavailable=config.BUILTIN_WEB_SMOKE_SKIP_UNAVAILABLE,
        user_text=smoke_user,
    )
    patched = apply_autofix_for_smoke_report(workspace, report)
    if patched:
        report = run_builtin_web_smoke_now(
            workspace,
            skip_if_unavailable=config.BUILTIN_WEB_SMOKE_SKIP_UNAVAILABLE,
            user_text=smoke_user,
        )
    lines = [
        SMOKE_FIX_PASS_PREFIX,
        "Fix ONLY the browser smoke failures listed below until run_web_smoke passes.",
        "Use read_file with line_numbers on CSS/HTML you edit; one selector per issue.",
        "Do not refactor unrelated code.",
    ]
    if patched:
        lines.append(f"Autofix already patched: {', '.join(patched)}.")
    if extra_note.strip():
        lines.append(extra_note.strip())
    lines.append("")
    if report.passed:
        lines.append("Smoke currently passes — verify with run_web_smoke and reply done.")
    else:
        lines.append("Failures:")
        for item in report.failures[:10]:
            err = str(item.get("error", item.get("name", "?")))[:900]
            lines.append(f"• {err}")
        for rel in report.artifacts[:4]:
            lines.append(f"• Screenshot: {rel}")
    return "\n".join(lines)


def run_smoke_fixup_command(session: Any, ui: Any) -> None:
    """Slash /smokefix — autofix, then a focused agent turn if needed."""
    ws = session.workspace.resolve()
    prompt = build_smoke_fixup_user_message(ws)
    low = prompt.lower()
    if "smoke currently passes" in low:
        ui.status("Web smoke: already passing (autofix checked).")
        return
    ui.status("Starting smoke-fix pass (focused steps, run_web_smoke enabled)…")
    session.run_turn(prompt, ui)