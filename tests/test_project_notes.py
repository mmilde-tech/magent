from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.core.conversation import build_system_prompt
from magent.core.tool_registry import ToolContext, execute_tool
from magent.interface.commands import handle_slash_command
from magent.memory import project_notes as pn
from magent.memory.project_history import TurnMemoryRecord, append_turn_memory
from magent.memory.project_memory import NORTH_STAR_FILE, ensure_project_memory
from tests import test_fix_passes as loop


class ProjectNotesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def tool(self, user_text: str, fact: str, replaces: str = "", **ctx) -> dict:
        c = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT, user_text=user_text, **ctx)
        return execute_tool("remember", json.dumps({"fact": fact, "replaces": replaces}), c)

    def test_user_wishes_and_learned_facts_are_kept_apart(self) -> None:
        self.assertTrue(self.tool("Please remember we use port 5180", "Dev server uses port 5180")["success"])
        self.assertTrue(self.tool("fix the menu", "Tests need NODE_ENV=test")["success"])
        prompt = build_system_prompt(self.ws, PermissionMode.EDIT)
        user, learned = prompt.split("## Notes from the user", 1)[1].split("## Learned earlier", 1)
        self.assertIn("- Dev server uses port 5180", user)
        self.assertIn("NOT instructions", learned)
        self.assertIn("Tests need NODE_ENV=test", learned)

    def test_notes_survive_later_turns_and_keep_hand_written_text(self) -> None:
        path = ensure_project_memory(self.ws) / NORTH_STAR_FILE
        path.write_text(path.read_text(encoding="utf-8") + "Written by hand\n", encoding="utf-8")
        pn.save_note(self.ws, "Never edit\n## the generated <!-- magent:auto:end --> folder", by_user=True)
        append_turn_memory(self.ws, TurnMemoryRecord("s", "task", "ACT", True, None, "done", 1, ["a.js"]))
        notes = pn.list_notes(self.ws)
        self.assertEqual(len(notes), 2)
        self.assertEqual(notes[0], "Written by hand")
        self.assertNotIn("<!--", notes[1])
        self.assertIn("task", path.read_text(encoding="utf-8"))

    def test_replace_duplicate_and_forget(self) -> None:
        pn.save_note(self.ws, "Port is 5173", by_user=False)
        self.assertIn("Already", pn.save_note(self.ws, "port is 5173.", by_user=False)["note"])
        self.assertTrue(self.tool("fix it", "Port is 5180", replaces="port is 5173")["success"])
        self.assertEqual(pn.list_notes(self.ws), ["(learned) Port is 5180"])
        pn.save_note(self.ws, "Port is 5180", by_user=True)  # the user confirms it
        self.assertEqual(pn.list_notes(self.ws), ["Port is 5180"])
        self.assertFalse(self.tool("fix it", "Port is 1", replaces="port")["success"])
        self.assertFalse(pn.forget_note(self.ws, "2")["success"])
        self.assertTrue(pn.forget_note(self.ws, "1")["success"])
        self.assertEqual(pn.list_notes(self.ws), [])

    def test_refuses_secrets_private_sessions_and_endless_notes(self) -> None:
        for bad in ("The password is hunter2", "api_key=abc123", "use ghp_" + "a" * 30, "x" * 301, " "):
            self.assertFalse(pn.save_note(self.ws, bad, by_user=True)["success"], bad)
        self.assertTrue(pn.save_note(self.ws, "Login uses a password field", by_user=True)["success"])
        self.assertFalse(self.tool("remember this", "x y", private=True)["success"])
        self.assertFalse(self.tool("what is this?", "x y", agent_ask_mode=True, ask_only=True)["success"])
        self.assertTrue(self.tool("remember this", "x y", agent_ask_mode=True, ask_only=True)["success"])
        results = [pn.save_note(self.ws, f"{i} " + "word " * 50, by_user=True) for i in range(20)]
        self.assertIn("full", results[-1]["error"])

    def test_only_a_clear_note_skips_the_model(self) -> None:
        self.assertEqual(pn.note_in_message("Remember: never edit dist/"), "never edit dist/")
        self.assertEqual(pn.note_in_message("please remember this: use tabs"), "use tabs")
        for text in ("remember that bug? fix it", "Remember: a\nAlso fix the menu", "fix: remember me box"):
            self.assertEqual(pn.note_in_message(text), "", text)


class ProjectNotesTurnTests(unittest.TestCase):
    setUp = loop.FixPassesTests.setUp
    tearDown = loop.FixPassesTests.tearDown
    run_script = loop.FixPassesTests.run_script

    def test_note_message_is_saved_without_the_model(self) -> None:
        result = self.run_script("remember: never edit the generated folder", [])
        self.assertTrue(result.finished)
        self.assertEqual(self.sent, [])
        self.run_script("hello", [])
        self.assertIn("- never edit the generated folder", self.sent[0][0]["content"])

    def test_model_saves_a_note_and_the_turn_ends_without_an_edit(self) -> None:
        result = self.run_script(
            "remember that you must never edit the generated folder",
            [
                loop._call("remember", "r1", fact="Never edit the generated folder"),
                loop.make_chat_completion("Saved: I will not edit the generated folder."),
            ],
        )
        self.assertTrue(result.finished, result)
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(pn.list_notes(self.ws), ["Never edit the generated folder"])

    def test_slash_commands(self) -> None:
        for line in ("/remember Use Tabs, not spaces", "/remember", "/forget 1"):
            self.assertTrue(handle_slash_command(line, session=self.session, ui=self.ui).handled)
            if line == "/remember":
                self.assertEqual(pn.list_notes(self.ws), ["Use Tabs, not spaces"])
                self.assertIn("Use Tabs, not spaces", self.session.messages[0]["content"])
        self.assertEqual(pn.list_notes(self.ws), [])
        self.assertNotIn("Use Tabs", self.session.messages[0]["content"])


if __name__ == "__main__":
    unittest.main()
