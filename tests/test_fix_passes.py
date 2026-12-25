"""End-to-end: the agent loop reads less, saves open issues, and goes on with a fresh context."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent import config
from magent.config import PermissionMode
from magent.core.execution_loop import AgentSession
from magent.core.issue_ledger import LEDGER_REL, RESUME_TAG, load_ledger
from tests.harness.capture_ui import CaptureUI
from tests.harness.fake_llm import make_chat_completion, make_tool_call

_FLAGS = (
    "BUILTIN_WEB_SMOKE_ENABLED",
    "VERIFY_GATE_ENABLED",
    "READ_BEFORE_EDIT_ENABLED",
    "READ_BEFORE_EDIT_GATE_ON_COMPLETE",
    "TYPECHECK_GATE_ENABLED",
    "EDIT_PREVIEW_ENABLED",
    "ACT_REPORT_GATE_ENABLED",
    "RUNTIME_VERIFY_GATE_ENABLED",
)


def _call(name: str, call_id: str, **args):
    return make_chat_completion("", [make_tool_call(name, args, call_id=call_id)])


class FixPassesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.patches = [patch.object(config, flag, False) for flag in _FLAGS] + [
            patch("magent.core.execution_loop.lmstudio.llm_detail", return_value=None),
            patch("magent.core.execution_loop.lmstudio.ensure_model_loaded"),
            patch(
                "magent.core.execution_loop.lmstudio.reconcile_model_choice",
                return_value=("fake-model", None),
            ),
            patch("magent.core.execution_loop.create_lm_studio_client", return_value=MagicMock()),
        ]
        for p in self.patches:
            p.start()
        self.sent: list[list[dict]] = []
        self.ui = CaptureUI()
        self.session = AgentSession(
            workspace=self.ws, model_id="fake-model", permission=PermissionMode.EDIT, streaming=False
        )

    def tearDown(self) -> None:
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def run_script(self, text: str, replies: list):
        replies = list(replies)
        self.tools_sent: list = []

        def chat(*_args, **kwargs):
            self.sent.append([dict(m) for m in kwargs["messages"]])
            self.tools_sent.append(kwargs.get("tools"))
            return replies.pop(0) if replies else make_chat_completion("Nothing more to do.")

        with patch("magent.core.execution_loop.complete_chat", side_effect=chat):
            return self.session.run_turn(text, self.ui)

    def two_bugs(self) -> None:
        (self.ws / "a.js").write_text("function a() {\n  return 1;\n}\n", encoding="utf-8")
        (self.ws / "b.js").write_text("function b() {\n  return 1;\n}\n", encoding="utf-8")

    REPORT = [
        {"id": "1", "file": "a.js", "problem": "a returns 1", "root_cause": "typo", "fix": "return 2"},
        {"id": "2", "file": "b.js", "problem": "b returns 1", "root_cause": "typo", "fix": "return 2"},
    ]

    def test_each_issue_gets_a_pass_with_fresh_context(self) -> None:
        self.two_bugs()
        result = self.run_script(
            "fix the bugs: a and b return the wrong number",
            [
                _call("report_issues", "r1", issues=self.REPORT),
                _call("edit_file", "e1", path="a.js", old_string="return 1;", new_string="return 2;"),
                make_chat_completion("Corrected a.js, it returned the wrong value.\nFixed: 1"),
                _call("edit_file", "e2", path="b.js", old_string="return 1;", new_string="return 2;"),
                make_chat_completion("Corrected b.js, same cause.\nFixed: 2"),
            ],
        )
        self.assertTrue(result.finished, result.error)
        self.assertIn("return 2", (self.ws / "a.js").read_text(encoding="utf-8"))
        self.assertIn("return 2", (self.ws / "b.js").read_text(encoding="utf-8"))
        self.assertEqual(load_ledger(self.ws).open_issues(), [])
        second = next(
            m for m in self.sent if any(RESUME_TAG in str(x.get("content")) for x in m)
        )
        self.assertFalse(any(x.get("role") == "tool" for x in second))
        self.assertIn("Work on this issue only: 2", second[-1]["content"])
        # Both passes are one request, so one undo step and one list of changed files.
        self.assertEqual(len(self.session._turn_undo_marks), 1)
        self.assertEqual(self.session.last_turn_touched, {"a.js", "b.js"})

    def test_step_limit_is_reported_and_continue_resumes(self) -> None:
        self.two_bugs()
        with patch.object(config, "MAX_HARNESS_EDIT_ITERATIONS", 2), patch.object(
            config, "MAX_AGENT_ITERATIONS", 2
        ):
            result = self.run_script(
                "fix the bugs: a and b return the wrong number",
                [
                    _call("report_issues", "r1", issues=self.REPORT),
                    _call("read_file", "c1", path="a.js"),
                    make_chat_completion("a.js line 2 is wrong, next: edit it.\nFixed: none"),
                ],
            )
        self.assertFalse(result.finished)
        self.assertIn("step limit", result.error)
        self.assertIn("next: edit it", result.assistant_text)
        # A different tool list would make the server read the whole conversation again.
        self.assertEqual(self.tools_sent[-1], self.tools_sent[-2])
        self.assertTrue(self.tools_sent[-1])
        ledger = load_ledger(self.ws)
        self.assertEqual([i.id for i in ledger.open_issues()], ["1", "2"])
        self.assertFalse(ledger.finished)

        self.sent.clear()
        with patch.object(config, "FIX_PASSES", 1):
            self.run_script("continue", [make_chat_completion("Cannot do it.\nFixed: none")])
        self.assertIn("fix the bugs: a and b return", self.sent[0][-1]["content"])
        self.assertIn("Work on this issue only: 1", self.sent[0][-1]["content"])
        self.assertIn("next: edit it", self.sent[0][-1]["content"])
        self.assertEqual(len(load_ledger(self.ws).open_issues()), 2)

    def test_long_file_is_outlined_then_read_by_symbol_once(self) -> None:
        body = "".join(f"function f{i}() {{\n  return {i};\n}}\n" for i in range(120))
        (self.ws / "big.js").write_text(body, encoding="utf-8")
        self.run_script(
            "the color of f7 does not change",
            [
                _call("read_file", "c1", path="big.js"),
                _call("read_file", "c2", path="big.js", symbol="f7"),
                _call("read_file", "c3", path="big.js", start_line=22, end_line=23),
                make_chat_completion("f7 returns a constant."),
            ],
        )
        tool = {
            m["tool_call_id"]: json.loads(m["content"])
            for m in self.sent[-1]
            if m.get("role") == "tool"
        }
        self.assertTrue(tool["c1"]["outline_only"])
        self.assertIn("22-24 f7", tool["c1"]["outline"])
        self.assertIn("return 7", tool["c2"]["content"])
        self.assertNotIn("return 8", tool["c2"]["content"])
        self.assertTrue(tool["c3"]["already_read"])

    def test_private_session_writes_no_ledger(self) -> None:
        self.two_bugs()
        self.session.session_record = MagicMock(id="priv-abc")
        result = self.run_script(
            "fix the bugs: a and b return the wrong number",
            [
                _call("report_issues", "r1", issues=self.REPORT),
                _call("edit_file", "e1", path="a.js", old_string="return 1;", new_string="return 2;"),
                make_chat_completion("Corrected a.js.\nFixed: 1"),
            ],
        )
        self.assertTrue(result.finished, result.error)
        self.assertFalse((self.ws / LEDGER_REL).exists())

    def test_small_finished_task_leaves_no_ledger(self) -> None:
        self.two_bugs()
        self.run_script(
            "make a return 2",
            [
                _call("edit_file", "e1", path="a.js", old_string="return 1;", new_string="return 2;"),
                make_chat_completion("Changed a.js to return 2."),
            ],
        )
        self.assertIn("return 2", (self.ws / "a.js").read_text(encoding="utf-8"))
        self.assertFalse((self.ws / LEDGER_REL).exists())

    def test_stale_ledger_does_not_take_over_unrelated_request(self) -> None:
        """An open issue left by an older, cancelled request must not start a second pass."""
        self.two_bugs()
        stale = {
            "task": "fix the bug in b",
            "issues": [
                {
                    "id": "1",
                    "file": "b.js",
                    "symbol_or_lines": "b",
                    "problem": "b returns 1",
                    "fix": "return 2",
                    "status": "open",
                }
            ],
            "handoff": "",
            "files": ["b.js"],
            "finished": False,
        }
        (self.ws / LEDGER_REL).parent.mkdir(parents=True, exist_ok=True)
        (self.ws / LEDGER_REL).write_text(json.dumps(stale), encoding="utf-8")
        result = self.run_script(
            "make a return 2",
            [
                _call("edit_file", "e1", path="a.js", old_string="return 1;", new_string="return 2;"),
                make_chat_completion("Changed a.js to return 2."),
            ],
        )
        self.assertTrue(result.finished, result.error)
        self.assertFalse(
            any(RESUME_TAG in str(x.get("content")) for m in self.sent for x in m),
            "the old saved task was injected into an unrelated request",
        )
        self.assertIn("return 1", (self.ws / "b.js").read_text(encoding="utf-8"))
        users = [m for m in self.session.messages if m.get("role") == "user"]
        self.assertEqual(len(users), 1)
        # The old task stays on disk for an explicit "continue".
        self.assertEqual([i.id for i in load_ledger(self.ws).open_issues()], ["1"])


if __name__ == "__main__":
    unittest.main()
