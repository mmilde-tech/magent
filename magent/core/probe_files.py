# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Debug and repro scripts the model writes for itself during a fix turn.

Editing such a script is not progress on the fix: it must not extend the step budget, and a turn
that only edits and re-runs it ("add one more console.log, run again") gets a nudge and then ends.
Not part of the system prompt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from magent import config

_PROBE_STEM = re.compile(
    r"(?i)^(?:repro|reproduce|debug|probe|scratch|tmp|temp)(?:$|[-_.])"
)
_TEST_DIRS = frozenset({"test", "tests", "__tests__", "spec", "specs", "e2e"})
_USER_WANTS_TESTS = re.compile(
    r"(?iu)\b(?:tests?|unit\s*tests?|specs?|e2e|test\s+suite|testing)\b"
)


def _norm(rel: str) -> str:
    return rel.strip().replace("\\", "/").removeprefix("./")


def is_probe_path(rel: str, *, created_this_turn: bool, user_text: str = "") -> bool:
    """True for a throwaway script the model made to investigate, not part of the fix.

    A file named like ``repro-*``, ``debug-*``, ``probe-*``, ``scratch-*`` counts, and so does a
    new file under a test folder when the user did not ask for tests. A file the user named is
    never a probe.
    """
    rel = _norm(rel)
    if not rel:
        return False
    p = PurePosixPath(rel)
    request = (user_text or "").lower()
    if p.name.lower() in request:
        return False
    if _PROBE_STEM.match(p.name):
        return True
    if rel.startswith(".local-agent/") and created_this_turn:
        return True
    if not created_this_turn or _USER_WANTS_TESTS.search(user_text or ""):
        return False
    return any(part.lower() in _TEST_DIRS for part in p.parts[:-1])


def probe_loop_guidance(paths: list[str], edits: int) -> str:
    names = ", ".join(paths[:3])
    return (
        f"You changed {names} {edits} times and changed no project file. Adding more logging to "
        "a probe script is not progress. A script that runs the page in jsdom or Node has no "
        "layout: it cannot show elements covering others, CSS pointer-events, z-index or sizes. "
        "Use verify_runtime in a real browser instead, or edit the project code now with your "
        "best explanation of the cause. If you cannot find it, stop and write what you found."
    )


_NO_LAYOUT_DOM = re.compile(r"""(?:from\s+|require\(\s*)["'](?:jsdom|happy-dom|linkedom)["']""")

NO_LAYOUT_DOM_HINT = (
    "Note: jsdom-style DOMs have no layout and no hit-testing. An event you dispatch to an "
    "element always reaches it, so this script cannot show a bug where something covers the "
    "element (an overlay, a ::before/::after with position:absolute, z-index, pointer-events) "
    "or where sizes and positions matter. For click, drag or hover bugs use verify_runtime, "
    "which uses a real mouse in a real browser."
)


def no_layout_dom_hint(text: str) -> str:
    """Hint when a probe script loads the page in a DOM without layout."""
    return NO_LAYOUT_DOM_HINT if _NO_LAYOUT_DOM.search(text or "") else ""


def probe_loop_stop_note(paths: list[str]) -> str:
    return (
        f"Stopping: the last steps only changed and re-ran {', '.join(paths[:3])} without a change "
        "to the project."
    )


@dataclass
class ProbeLoopGuard:
    """Counts edits to probe scripts since the last edit to a real project file."""

    nudge_at: int = field(default_factory=lambda: config.PROBE_LOOP_NUDGE_AT)
    stop_at: int = field(default_factory=lambda: config.PROBE_LOOP_STOP_AT)
    edits: int = 0
    paths: list[str] = field(default_factory=list)
    nudged: bool = False

    def project_edit(self) -> None:
        self.edits = 0
        self.paths.clear()
        self.nudged = False

    def probe_edit(self, rel: str) -> str:
        """Record one probe edit. Returns "", "nudge" or "stop"."""
        rel = _norm(rel)
        self.edits += 1
        if rel not in self.paths:
            self.paths.append(rel)
        if self.stop_at > 0 and self.edits >= self.stop_at:
            return "stop"
        if self.nudge_at > 0 and self.edits >= self.nudge_at and not self.nudged:
            self.nudged = True
            return "nudge"
        return ""
