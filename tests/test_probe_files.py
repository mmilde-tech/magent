# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent import config
from magent.config import PermissionMode
from magent.core.edit_turn_guidance import pointer_interaction_hint
from magent.core.probe_files import (
    ProbeLoopGuard,
    is_probe_path,
    no_layout_dom_hint,
)
from tests.harness.capture_ui import CaptureUI
from tests.harness.fake_llm import make_chat_completion, make_tool_call


class ProbePathTests(unittest.TestCase):
    def test_probe_names(self) -> None:
        for rel in ("tests/repro-waste.mjs", "debug_drop.js", "probe.py", "scripts/scratch-1.ts"):
            self.assertTrue(is_probe_path(rel, created_this_turn=False), rel)

    def test_project_files_are_not_probes(self) -> None:
        for rel in ("js/game.js", "css/style.css", "src/debugger.ts", "tests/game.test.js"):
            self.assertFalse(is_probe_path(rel, created_this_turn=False), rel)

    def test_new_file_in_test_folder_is_probe_unless_user_wants_tests(self) -> None:
        rel = "tests/waste-drag.mjs"
        self.assertTrue(is_probe_path(rel, created_this_turn=True, user_text="Drag is broken. Fix it."))
        self.assertFalse(
            is_probe_path(rel, created_this_turn=True, user_text="Fix drag and add a test for it.")
        )
        self.assertFalse(is_probe_path(rel, created_this_turn=False, user_text="Fix drag."))

    def test_file_named_by_user_is_never_a_probe(self) -> None:
        self.assertFalse(
            is_probe_path("tests/repro-waste.mjs", created_this_turn=True,
                          user_text="Make tests/repro-waste.mjs pass")
        )

    def test_new_scratch_under_local_agent(self) -> None:
        self.assertTrue(is_probe_path(".local-agent/check.js", created_this_turn=True))
        self.assertFalse(is_probe_path(".local-agent/check.js", created_this_turn=False))


class ProbeLoopGuardTests(unittest.TestCase):
    def test_nudge_once_then_stop(self) -> None:
        g = ProbeLoopGuard(nudge_at=3, stop_at=6)
        verdicts = [g.probe_edit("tests/repro.mjs") for _ in range(6)]
        self.assertEqual(verdicts, ["", "", "nudge", "", "", "stop"])

    def test_project_edit_resets(self) -> None:
        g = ProbeLoopGuard(nudge_at=3, stop_at=6)
        for _ in range(5):
            g.probe_edit("tests/repro.mjs")
        g.project_edit()
        self.assertEqual(g.probe_edit("tests/repro.mjs"), "")
        self.assertEqual(g.edits, 1)

    def test_zero_disables(self) -> None:
        g = ProbeLoopGuard(nudge_at=0, stop_at=0)
        self.assertEqual({g.probe_edit("debug.js") for _ in range(20)}, {""})


class HintTests(unittest.TestCase):
    def test_no_layout_dom_hint(self) -> None:
        self.assertTrue(no_layout_dom_hint('import { JSDOM } from "jsdom";\n'))
        self.assertTrue(no_layout_dom_hint("const { JSDOM } = require('jsdom')"))
        self.assertEqual(no_layout_dom_hint("import { chromium } from 'playwright';"), "")

    def test_pointer_hint_for_broken_interaction(self) -> None:
        for text in (
            "Issue: dragging from waste stack is not working. Fix the issue.",
            "Clicking the save button does nothing... it doesn't respond",
            "I can't drag the slider handle anymore",
        ):
            self.assertIn("pointer-events", pointer_interaction_hint(text), text)

    def test_no_pointer_hint_otherwise(self) -> None:
        for text in (
            "Add a button that exports the list as CSV",
            "The header color is broken",
            "Make cards draggable",
        ):
            self.assertEqual(pointer_interaction_hint(text), "", text)


class ProbeLoopTurnTests(unittest.TestCase):
    """A turn that only rewrites a repro script ends early with a hand-off note."""

    @patch.object(config, "BUILTIN_WEB_SMOKE_ENABLED", False)
    @patch.object(config, "VERIFY_GATE_ENABLED", False)
    @patch.object(config, "READ_BEFORE_EDIT_ENABLED", False)
    @patch.object(config, "READ_BEFORE_EDIT_GATE_ON_COMPLETE", False)
    @patch.object(config, "TYPECHECK_GATE_ENABLED", False)
    @patch.object(config, "EDIT_PREVIEW_ENABLED", False)
    @patch.object(config, "ACT_REPORT_GATE_ENABLED", False)
    @patch.object(config, "RUNTIME_VERIFY_GATE_ENABLED", False)
    @patch.object(config, "PROBE_LOOP_NUDGE_AT", 3)
    @patch.object(config, "PROBE_LOOP_STOP_AT", 6)
    @patch("magent.core.execution_loop.complete_chat")
    @patch("magent.core.execution_loop.lmstudio.llm_detail", return_value=None)
    @patch("magent.core.execution_loop.lmstudio.ensure_model_loaded")
    @patch(
        "magent.core.execution_loop.lmstudio.reconcile_model_choice",
        return_value=("fake-model", None),
    )
    @patch("magent.core.execution_loop.create_lm_studio_client", return_value=MagicMock())
    def test_probe_rewrites_stop_the_turn(self, _client, _reconcile, _ensure, _detail, mock_chat) -> None:
        from magent.core.execution_loop import AgentSession

        scripted = [
            make_chat_completion(
                "Probing.",
                [
                    make_tool_call(
                        "write_file",
                        {
                            "path": "tests/repro-drag.mjs",
                            "content": f'import {{ JSDOM }} from "jsdom";\nconsole.log({i});\n',
                        },
                        call_id=f"c{i}",
                    )
                ],
            )
            for i in range(12)
        ]
        handoff = make_chat_completion("Found nothing yet.\nFixed: none")

        def _next_chat(*_args, **_kwargs):
            if kwargs_tools_free(_kwargs) or not scripted:
                return handoff
            return scripted.pop(0)

        mock_chat.side_effect = _next_chat
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html><body><div id='a'></div></body></html>", encoding="utf-8")
            session = AgentSession(
                workspace=ws,
                model_id="fake-model",
                permission=PermissionMode.EDIT,
                streaming=False,
            )
            ui = CaptureUI()
            result = session.run_turn("Dragging the box does not work. Fix it.", ui)

            self.assertFalse(result.finished)
            self.assertIn("step limit", (result.error or "").lower())
            # Stopped after the 6th probe write, not after all 12.
            self.assertEqual(len(scripted), 6)
            tool_text = "\n".join(
                str(m.get("content")) for m in session.messages if m.get("role") == "tool"
            )
            self.assertIn("jsdom-style DOMs have no layout", tool_text.replace("\\", ""))
            self.assertIn("changed no project file", tool_text)
            self.assertTrue(any("debug script" in ln for ln in ui.lines))


def kwargs_tools_free(kwargs: dict) -> bool:
    """The hand-off call asks for a reply without thinking."""
    return kwargs.get("thinking") is False


if __name__ == "__main__":
    unittest.main()
