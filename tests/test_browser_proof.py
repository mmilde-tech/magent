# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""A web bug fix needs a browser check that fails on the old files and passes on the new ones."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent import config
from magent.config import PermissionMode
from magent.core.browser_proof import (
    NOT_PROVEN,
    BrowserProof,
    bug_report_turn,
    files_before,
    has_assertion,
)
from magent.core.execution_loop import AgentSession
from magent.core.intent_signals import user_has_edit_intent, user_layout_edit_turn, user_read_only_intent
from magent.core.turn_completion import TurnTrustReport
from magent.core.turn_gates import run_browser_proof_gate
from magent.security.backups import ChangeRecord
from tests.harness.capture_ui import CaptureUI
from tests.harness.fake_llm import make_chat_completion, make_tool_call
from magent.tools.runtime_assertions import _playwright_missing, run_runtime_assertions

PAGE = (
    '<!DOCTYPE html><html><head><meta charset="utf-8"><title>t</title></head><body>'
    '<button id="b">add</button><p id="n">0</p><script src="app.js"></script></body></html>'
)
JS = 'let n = 0;\ndocument.getElementById("b").onclick = () => { n += %s; document.getElementById("n").textContent = n; };\n'
REAL_CHECK = [
    {"click": "#b"},
    {"assert_evaluate": {"expression": "() => document.getElementById('n').textContent === '1'"}},
]
EMPTY_CHECK = [{"assert_evaluate": {"expression": "() => !!document.getElementById('b')"}}]
PASSED = {"success": True, "passed": True}


def _site(root: Path) -> None:
    (root / "index.html").write_text(PAGE, encoding="utf-8")
    (root / "app.js").write_text(JS % "1", encoding="utf-8")


class IntentTests(unittest.TestCase):
    def test_bug_reports_are_not_read_only(self) -> None:
        for msg in (
            "The colors do not change when I click play. Fix it.",
            "Fix the header. Do not change the footer.",
            "Dragging is broken. The first and last point must change the curve.",
            "Fix the bug. Find the cause before you change anything.",
            "Do not edit yet. Find the cause. Then fix it.",
        ):
            with self.subTest(msg=msg):
                self.assertFalse(user_read_only_intent(msg))
                self.assertTrue(user_has_edit_intent(msg))

    def test_real_holds_stay_read_only(self) -> None:
        for msg in (
            "Don't change anything, just explain the bug",
            "fix the header but show me the plan before you change anything",
            "What is wrong? Do not modify the files",
            "look at the code before changing anything",
            "do not edit yet",
        ):
            with self.subTest(msg=msg):
                self.assertTrue(user_read_only_intent(msg))

    def test_only_bug_reports_on_a_static_page_need_proof(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            _site(ws)
            self.assertTrue(bug_report_turn("The fill colour stops working. Fix only this.", ws))
            broken = "Position and scale do not move in the exported file. Fix it."
            self.assertFalse(user_layout_edit_turn(broken, ws))
            self.assertTrue(bug_report_turn(broken, ws))
            for msg in ("Add a dark theme button", "fix the typo in the title", "explain app.js"):
                with self.subTest(msg=msg):
                    self.assertFalse(bug_report_turn(msg, ws))


class ProofStateTests(unittest.TestCase):
    def test_page_loading_is_not_an_assertion(self) -> None:
        self.assertFalse(has_assertion([{"wait_for": "body"}, {"assert_no_js_errors": True}]))
        self.assertTrue(has_assertion([{"type": "assert", "expression": "() => true"}]))

    def test_only_identical_steps_count_as_repeated(self) -> None:
        proof = BrowserProof(required=True)
        proof.record({"page": "index.html", "steps": REAL_CHECK}, PASSED)
        self.assertTrue(proof.already_passed({"page": "index.html", "steps": REAL_CHECK}))
        self.assertFalse(proof.already_passed({"page": "index.html", "steps": EMPTY_CHECK}))
        proof.files_changed()
        self.assertFalse(proof.already_passed({"page": "index.html", "steps": REAL_CHECK}))

    def test_first_change_of_the_request_is_the_old_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            files = [Path(td) / n for n in ("0", "1", "2")]
            for f in files:
                f.write_text("x", encoding="utf-8")
            changes = [ChangeRecord("a.js", f, "", "edit_file") for f in files]
            changes.append(ChangeRecord("new.js", files[0], "", "created_file"))
            self.assertEqual(files_before(changes, 1), {"a.js": files[1], "new.js": None})


class GateTests(unittest.TestCase):
    def _gate(self, proof: BrowserProof, touched: set[str], verdict: str = "no_check"):
        trust = TurnTrustReport()
        with (
            patch("magent.tools.runtime_assertions._playwright_missing", return_value=None),
            patch.object(BrowserProof, "verdict", return_value=verdict),
        ):
            step = run_browser_proof_gate(
                workspace=Path("."), touched_paths=touched, proof=proof, before={},
                turn_trust=trust, ui=MagicMock(),
            )
        return step, trust

    def test_asks_then_finishes_with_an_honest_result(self) -> None:
        proof = BrowserProof(required=True)
        actions = [self._gate(proof, {"js/app.js"}) for _ in range(3)]
        self.assertEqual([s.action for s, _ in actions], ["retry", "retry", "proceed"])
        self.assertEqual(actions[-1][1].browser_proof, NOT_PROVEN)

    def test_other_turns_are_left_alone(self) -> None:
        self.assertEqual(self._gate(BrowserProof(), {"app.js"})[0].action, "proceed")
        for path in ("style.css", ".local-agent/x.js"):
            step, trust = self._gate(BrowserProof(required=True), {path})
            self.assertEqual((step.action, trust.browser_proof), ("proceed", "skipped"))

    def test_proven_fix_passes(self) -> None:
        step, trust = self._gate(BrowserProof(required=True), {"app.js"}, "passed")
        self.assertEqual((step.action, trust.browser_proof), ("proceed", "passed"))


@unittest.skipIf(_playwright_missing(), "Playwright not installed")
class RealBrowserTests(unittest.TestCase):
    def test_check_is_compared_with_the_old_files(self) -> None:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as old:
            ws = Path(td)
            _site(ws)
            before_js = Path(old) / "app.js"
            before_js.write_text(JS % "2", encoding="utf-8")
            probe = run_runtime_assertions(ws, "index.html", REAL_CHECK)
            if not probe.get("success"):
                self.skipTest(str(probe.get("error")))
            self.assertTrue(probe["passed"], probe)
            before = {"app.js": before_js}
            for steps, want in ((REAL_CHECK, "passed"), (EMPTY_CHECK, "passes_before")):
                proof = BrowserProof(required=True)
                proof.record({"page": "index.html", "steps": steps}, probe)
                self.assertEqual(proof.verdict(ws, before), want)
            self.assertEqual((ws / "app.js").read_text(encoding="utf-8"), JS % "1")

    @patch.object(config, "BUILTIN_WEB_SMOKE_ENABLED", False)
    @patch.object(config, "VERIFY_GATE_ENABLED", False)
    @patch.object(config, "EDIT_PREVIEW_ENABLED", False)
    @patch.object(config, "ACT_REPORT_GATE_ENABLED", False)
    @patch("magent.core.execution_loop.complete_chat")
    @patch("magent.core.execution_loop.lmstudio.llm_detail", return_value=None)
    @patch("magent.core.execution_loop.lmstudio.ensure_model_loaded")
    @patch("magent.core.execution_loop.lmstudio.reconcile_model_choice", return_value=("fake-model", None))
    @patch("magent.core.execution_loop.create_lm_studio_client", return_value=MagicMock())
    def _run(self, replies, _client, _reconcile, _ensure, _detail, chat):
        chat.side_effect = lambda *_a, **_k: (
            replies.pop(0) if replies else make_chat_completion("Done.")
        )
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            _site(ws)
            (ws / "app.js").write_text(JS % "2", encoding="utf-8")
            session = AgentSession(
                workspace=ws, model_id="fake-model", permission=PermissionMode.EDIT, streaming=False
            )
            ui = CaptureUI()
            result = session.run_turn("One click adds 2, that is wrong. Fix it.", ui)
            return result, "\n".join(ui.lines), (ws / "app.js").read_text(encoding="utf-8")

    @staticmethod
    def _call(name, args, n):
        return make_chat_completion("", [make_tool_call(name, args, call_id=f"c{n}")])

    def test_wrong_fix_and_weak_check_do_not_end_the_turn(self) -> None:
        check = {"page": "index.html"}
        result, log, js = self._run([
            self._call("read_file", {"path": "app.js"}, 1),
            self._call("edit_file", {"path": "app.js", "old_string": "let n = 0;", "new_string": "let n = 0; // fixed"}, 2),
            make_chat_completion("Done, it is fixed."),
            self._call("verify_runtime", {**check, "steps": EMPTY_CHECK}, 3),
            make_chat_completion("Done, verified."),
            self._call("verify_runtime", {**check, "steps": REAL_CHECK}, 4),
            self._call("edit_file", {"path": "app.js", "old_string": "n += 2", "new_string": "n += 1"}, 5),
            self._call("verify_runtime", {**check, "steps": REAL_CHECK}, 6),
            make_chat_completion("Root cause: it added 2. Fixed and checked."),
        ])
        self.assertTrue(result.finished, result.error)
        self.assertIn("n += 1", js)
        self.assertIn("retry 1/2: no check yet", log)
        self.assertIn("retry 2/2: check also passes on the old files", log)
        self.assertIn("fails on the old files and passes now", log)
        self.assertNotIn("Not proven", result.assistant_text)

    def test_unproven_fix_says_so(self) -> None:
        result, _log, _js = self._run([
            self._call("read_file", {"path": "app.js"}, 1),
            self._call("edit_file", {"path": "app.js", "old_string": "let n = 0;", "new_string": "let n = 0; // fixed"}, 2),
        ])
        self.assertTrue(result.finished, result.error)
        self.assertIn("Not proven in the browser", result.assistant_text)


if __name__ == "__main__":
    unittest.main()
