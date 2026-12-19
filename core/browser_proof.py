# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""A bug fix on a web page must be shown in the browser, not claimed.

The proof is one ``verify_runtime`` check with an assertion that passes on the fixed files and
fails on the files as they were before the request. A check that passes on both says nothing
about the bug, so "node --check is fine" or "the page loads" cannot close a bug report.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import config

BROWSER_PROOF_TAG = "[mAgent browser proof]"
NOT_PROVEN = "not proven"

_PAGE_CODE_SUFFIXES = (".js", ".mjs", ".cjs", ".html", ".htm")
_ASSERT_STEPS = ("assert_evaluate", "assert_computed_style", "assert_style_changed")
_MAX_BASELINE_RUNS = 3

_BUG_REPORT = re.compile(
    r"(?iu)\b(?:"
    r"fix(?:es|ed|ing)?|repair|bugs?|buggy|broken|wrong|incorrect|crash(?:es|ed)?|missing|"
    r"not\s+working|no\s+longer|stop(?:s|ped)?\s+working|"
    r"(?:does|do|is|are|did|will|can)(?:\s+not|n['’]?t)\s+(?!touch\b|edit\b|modify\b)\w+|"
    r"cannot|can['’]t|won['’]t|"
    r"reparieren|kaputt|falsch|corregir|arreglar|corriger|réparer|поправи|не\s+работи"
    r")\b"
)
_WORDING_ONLY = re.compile(r"(?iu)\b(?:typos?|spelling|misspell\w*|wording|grammar)\b")


def bug_report_turn(user_text: str, workspace: Path) -> bool:
    """The user reports wrong behaviour of a static page."""
    from core.intent_signals import (
        user_contrast_edit_task,
        user_layout_edit_turn,
        user_message_part,
        user_minimal_edit_scope,
        user_read_only_intent,
        user_revert_turn,
    )
    from core.project_profile import ProjectKind, get_project_profile

    if not config.BROWSER_PROOF_GATE_ENABLED:
        return False
    part = user_message_part(user_text or "")
    if not _BUG_REPORT.search(part) or _WORDING_ONLY.search(part):
        return False
    if (
        user_read_only_intent(user_text, workspace)
        or user_contrast_edit_task(user_text, workspace)
        or user_layout_edit_turn(user_text, workspace)
        or user_minimal_edit_scope(user_text, workspace)
        or (user_revert_turn(user_text) and len(part) < 200)
    ):
        return False
    return get_project_profile(workspace).kind == ProjectKind.STATIC_WEB


def browser_proof_user_suffix() -> str:
    return (
        "\n\n---\n"
        f"{BROWSER_PROOF_TAG} The user describes what they see; finding the cause is your job.\n"
        "1. Before the first edit, repeat the user's steps with verify_runtime (click, drag, fill, "
        "press) and read the real values with evaluate. Top-level const/let/function of classic "
        "scripts can be used inside evaluate.\n"
        "2. Write the expected behavior as assert_evaluate. It must FAIL now. If it passes, you "
        "have not reproduced the bug yet.\n"
        "3. Follow the wrong value back to the line that produces it, then edit.\n"
        "4. After the last edit run the same steps again; they must pass.\n"
        "mAgent runs your passing check on the old files too. A check that also passes there does "
        "not count. Earlier \"fixed\" notes in the project are not proof."
    )


def _normalized(steps: Any) -> list[dict[str, Any]]:
    from tools.runtime_assertions import normalize_step

    return [normalize_step(s) for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []


def has_assertion(steps: Any) -> bool:
    """True when the steps check a value; 'no JS errors' alone only says that the page loads."""
    return any(step.get(key) for step in _normalized(steps) for key in _ASSERT_STEPS)


def page_code_touched(touched_paths: Collection[str]) -> bool:
    for raw in touched_paths:
        rel = raw.replace("\\", "/").removeprefix("./").lower()
        if rel.endswith(_PAGE_CODE_SUFFIXES) and not rel.startswith(".local-agent/"):
            return True
    return False


def files_before(changes: list[Any], start: int) -> dict[str, Path | None]:
    """Each file changed since ``start`` → its content before that (None: it did not exist)."""
    before: dict[str, Path | None] = {}
    for rec in changes[max(0, start):]:
        rel = rec.relative_path.replace("\\", "/")
        if rel in before:
            continue
        if rec.operation == "created_file":
            before[rel] = None
        elif rec.backup_file.is_file():
            before[rel] = rec.backup_file
    return before


def _key(page: Any, steps: Any) -> str:
    return json.dumps([str(page or ""), steps], sort_keys=True, ensure_ascii=False, default=str)


@dataclass
class BrowserProof:
    """Browser checks of one pass and what they prove."""

    required: bool = False
    retries: int = 0
    passed: dict[str, tuple[str, list[dict[str, Any]]]] = field(default_factory=dict)
    _fails_before: dict[str, bool | None] = field(default_factory=dict)

    def record(self, args: dict[str, Any], result: dict[str, Any]) -> None:
        if result.get("skipped_redundant"):
            return
        steps = args.get("steps")
        key = _key(args.get("page"), steps)
        if result.get("success") and result.get("passed") is True and isinstance(steps, list):
            self.passed[key] = (str(args.get("page") or "index.html"), steps)
        else:
            self.passed.pop(key, None)

    def files_changed(self) -> None:
        """Every earlier pass is about files that no longer exist in that form."""
        self.passed.clear()

    def already_passed(self, args: dict[str, Any]) -> bool:
        return _key(args.get("page"), args.get("steps")) in self.passed

    def verdict(self, workspace: Path, before: dict[str, Path | None]) -> str:
        """'passed' | 'no_check' | 'passes_before' | 'unavailable'."""
        from tools.runtime_assertions import run_runtime_assertions

        checks = [(k, p, s) for k, (p, s) in self.passed.items() if has_assertion(s)]
        if not checks:
            return "no_check"
        if not before:
            return "unavailable"
        seen: list[bool | None] = []
        for key, page, steps in reversed(checks[-_MAX_BASELINE_RUNS:]):
            if key not in self._fails_before:
                if re.match(r"(?i)https?://", page.strip()):
                    self._fails_before[key] = None
                else:
                    try:
                        out = run_runtime_assertions(workspace, page, steps, replaced_files=before)
                    except Exception:  # a browser problem must not stop the turn
                        out = {}
                    usable = out.get("success") and not out.get("step_format_error")
                    self._fails_before[key] = (out.get("passed") is False) if usable else None
            seen.append(self._fails_before[key])
            if self._fails_before[key]:
                return "passed"
        return "passes_before" if False in seen else "unavailable"


_EXAMPLE = (
    '{"page": "index.html", "steps": [{"click": "#tool"}, {"drag": {"selector": "#shape", '
    '"dx": 60, "dy": 0}}, {"assert_evaluate": {"expression": "() => <expected value>", '
    '"message": "what is wrong"}}]}'
)


def proof_nudge(verdict: str) -> str:
    if verdict == "passes_before":
        return (
            f"{BROWSER_PROOF_TAG} Your verify_runtime check also passes on the files from before "
            "your edit, so it does not show the reported bug. Repeat the user's exact steps (real "
            "click/drag/fill, at the same time or position they describe) and assert the result "
            "they expect. If that check fails now, the bug is still there: find the first wrong "
            "value and fix its cause."
        )
    return (
        f"{BROWSER_PROOF_TAG} The fix is not shown in the browser yet. Syntax checks and reading "
        "the code do not prove it. Call verify_runtime with the user's steps and an "
        f"assert_evaluate for what they expect, for example {_EXAMPLE}. "
        "If it fails, fix the cause and run it again."
    )


NOT_PROVEN_NOTE = (
    "**Not proven in the browser:** mAgent has no check that fails on the old files and passes on "
    "the new ones. Please try your steps yourself before you rely on this fix."
)
