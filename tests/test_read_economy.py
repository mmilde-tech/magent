from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from magent import config
from magent.config import PermissionMode
from magent.core.fix_plan import FixIssue, FixPlanState
from magent.core.issue_ledger import (
    TaskLedger,
    close_issues,
    load_ledger,
    parse_fixed_ids,
    resumable,
    save_ledger,
    user_wants_resume,
)
from magent.core.repo_map_turn import repo_map_turn_suffix
from magent.core.turn_economy import ReadLedger, ShellRepeatGuard
from magent.core.turn_history import collapse_finished_turns
from magent.memory.project_history import TurnMemoryRecord, append_turn_memory, recent_work_suffix
from magent.memory.project_memory import load_stable_project_memory
from magent.tools.file_outline import file_symbols, find_symbol
from magent.tools.filesystem import tool_read_file, tool_search_in_files
from magent.tools.outline import tool_outline_file

_JS = """const App = {
  x: 1,
};
const uid = () => 1;
function draw(a) {
  const inner = () => {
    return '}';
  };
  return inner();
}
class Pen {
  move(x) {
    if (x) { return 1; }
  }
}
"""


class FileOutlineTests(unittest.TestCase):
    def test_javascript_ranges(self) -> None:
        labels = [s.label() for s in file_symbols(_JS, ".js")]
        self.assertEqual(
            labels, ["1-3 App", "4 uid", "5-10 draw", "11-15 Pen", "12-14 Pen.move"]
        )

    def test_wrapped_javascript_still_has_symbols(self) -> None:
        names = [s.name for s in file_symbols("(function () {\n  function a() {\n  }\n})();\n", ".js")]
        self.assertEqual(names, ["a"])

    def test_python_css_and_broken_input(self) -> None:
        py = "class A:\n    def f(self):\n        pass\n\n\ndef g():\n    pass\n"
        self.assertEqual([s.label() for s in file_symbols(py, ".py")], ["1-3 A", "2-3 A.f", "6-7 g"])
        css = ".a, .b {\n  color: red;\n}\n"
        self.assertEqual(find_symbol(css, "x.css", ".b").end, 3)
        self.assertEqual(file_symbols("def broken(:", ".py"), [])
        self.assertIsNone(find_symbol(_JS, "x.js", "missing"))


class WorkspaceCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()


class ReadToolTests(WorkspaceCase):
    def test_symbol_read_and_missing_symbol(self) -> None:
        (self.ws / "a.js").write_text(_JS, encoding="utf-8")
        res = tool_read_file(self.ws, "a.js", symbol="draw")
        self.assertEqual((res["start_line"], res["end_line"]), (5, 10))
        missing = tool_read_file(self.ws, "a.js", symbol="nope")
        self.assertFalse(missing["success"])
        self.assertIn("5-10 draw", missing["error"])

    def test_outline_tool_has_lines(self) -> None:
        (self.ws / "a.js").write_text(_JS, encoding="utf-8")
        self.assertIn("5-10 draw", tool_outline_file(self.ws, "a.js")["outline"])

    def test_search_with_pipe_falls_back_to_alternatives(self) -> None:
        (self.ws / "a.js").write_text(_JS, encoding="utf-8")
        res = tool_search_in_files(self.ws, "draw|absent", permission=PermissionMode.EDIT)
        self.assertEqual(len(res["matches"]), 1)
        self.assertIn("note", res)

    def test_ledger_refuses_only_visible_unchanged_text(self) -> None:
        path = self.ws / "a.js"
        path.write_text(_JS, encoding="utf-8")
        ledger = ReadLedger(self.ws)
        args = {"path": "a.js"}
        self.assertIsNone(ledger.answer_without_reading(args, []))
        res = tool_read_file(self.ws, "a.js")
        ledger.record("a.js", "c1", res)
        shown = [{"role": "tool", "tool_call_id": "c1", "content": json.dumps(res)}]
        self.assertTrue(ledger.answer_without_reading(args, shown)["already_read"])
        # Trimmed from the conversation: read again.
        trimmed = [{"role": "tool", "tool_call_id": "c1", "content": "{}"}]
        self.assertIsNone(ledger.answer_without_reading(args, trimmed))
        # Asked again and again: served, so the turn cannot get stuck.
        self.assertIsNotNone(ledger.answer_without_reading(args, shown))
        self.assertIsNone(ledger.answer_without_reading(args, shown))
        # Changed on disk: read again.
        ledger = ReadLedger(self.ws)
        ledger.record("a.js", "c1", res)
        path.write_text(_JS + "// x\n", encoding="utf-8")
        self.assertIsNone(ledger.answer_without_reading(args, shown))

    def test_second_whole_read_of_long_file_is_served(self) -> None:
        (self.ws / "a.js").write_text(_JS, encoding="utf-8")
        with patch.object(config, "READ_OUTLINE_OVER_LINES", 5):
            ledger = ReadLedger(self.ws)
            self.assertTrue(ledger.answer_without_reading({"path": "a.js"}, [])["outline_only"])
            self.assertIsNone(ledger.answer_without_reading({"path": "a.js"}, []))
        outside = {"path": "../a.js"}
        self.assertIsNone(ReadLedger(self.ws / "sub").answer_without_reading(outside, []))

    def test_shell_probe_variants(self) -> None:
        guard = ShellRepeatGuard()
        results = [guard.check(f"python -c 'print({i})'") for i in range(5)]
        self.assertEqual(results, [None] * 5)
        self.assertTrue(guard.hint)
        self.assertIn("Not run", guard.check("python -c 'print(99)'"))
        guard.file_changed()
        self.assertIsNone(guard.check("python -c 'print(99)'"))
        self.assertEqual(guard.hint, "")


class LedgerTests(WorkspaceCase):
    def test_round_trip_and_damage(self) -> None:
        save_ledger(self.ws, TaskLedger(task="fix it", issues=[FixIssue("1", "a.js", "", "p", "f")]))
        self.assertEqual(load_ledger(self.ws).open_issues()[0].file, "a.js")
        self.assertIsNotNone(resumable(self.ws, "please continue"))
        self.assertIsNone(resumable(self.ws, "add a button"))
        (self.ws / ".local-agent" / "issues.json").write_text("[1", encoding="utf-8")
        self.assertIsNone(load_ledger(self.ws))

    def test_resume_wording(self) -> None:
        for text in ("continue", "ok, go on", "Yes please continue with the fixes", "keep going"):
            self.assertTrue(user_wants_resume(text), text)
        for text in ("the animation should continue after the last frame", "fix the resume button"):
            self.assertFalse(user_wants_resume(text), text)

    def test_fixed_line(self) -> None:
        self.assertEqual(parse_fixed_ids("Done.\n**Fixed:** 1, 3"), {"1", "3"})
        self.assertEqual(parse_fixed_ids("Fixed: none"), set())
        self.assertIsNone(parse_fixed_ids("I fixed the bug."))

    def test_unlisted_issue_stays_open(self) -> None:
        plan = FixPlanState(issues=[FixIssue("1", "a.js", "", "p", "f"), FixIssue("2", "a.js", "", "q", "f")])
        closed = close_issues(plan, finished=True, edited=True, touched={"a.js"}, fixed_ids={"1"})
        self.assertEqual((closed, plan.issues[0].status, plan.issues[1].status), (1, "unverified", "open"))


class MemoryTests(WorkspaceCase):
    def test_history_collapses_to_request_and_answer(self) -> None:
        messages = [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "fix a"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
            {"role": "tool", "tool_call_id": "1", "content": "x" * 30_000},
            {"role": "assistant", "content": "Cause was b."},
        ]
        out, changed = collapse_finished_turns(messages)
        self.assertTrue(changed)
        self.assertEqual([m["role"] for m in out], ["system", "user", "assistant"])
        self.assertEqual(out[-1]["content"], "Cause was b.")
        messages[3]["content"] = "short"
        self.assertFalse(collapse_finished_turns(messages)[1])

    def test_recent_work_reaches_the_turn_but_not_the_system_prompt(self) -> None:
        append_turn_memory(
            self.ws,
            TurnMemoryRecord(
                session_id="s",
                user_text="color is frozen",
                mode_label="edit",
                finished=True,
                error=None,
                assistant_preview="pose ignored the fill key",
                iterations=3,
                files_modified=["js/app.js"],
            ),
        )
        suffix = recent_work_suffix(self.ws)
        self.assertIn("pose ignored the fill key", suffix)
        self.assertIn("js/app.js", suffix)
        self.assertNotIn("pose ignored", load_stable_project_memory(self.ws))

    def test_map_needs_no_fix_wording_and_shows_dependencies(self) -> None:
        (self.ws / "state.js").write_text("function makeElement() {\n}\n", encoding="utf-8")
        (self.ws / "app.js").write_text("function start() {\n  makeElement();\n}\n", encoding="utf-8")
        text = repo_map_turn_suffix(self.ws, "the fill color does not animate", ask_mode=False)
        self.assertIn("makeElement:1", text)
        self.assertIn("uses state.js (makeElement)", text)
        self.assertEqual(repo_map_turn_suffix(self.ws, "hello", ask_mode=False), "")


if __name__ == "__main__":
    unittest.main()
