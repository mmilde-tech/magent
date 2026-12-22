from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.memory.project_history import (
    TurnMemoryRecord,
    append_turn_memory,
    clear_turn_history,
    refresh_north_star,
)
from magent.memory.project_memory import load_project_memory_summary


class ProjectHistoryTests(unittest.TestCase):
    def test_append_updates_north_star(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            rec = TurnMemoryRecord(
                session_id="abc12345",
                user_text="fix theme toggle",
                mode_label="ACT",
                finished=True,
                error=None,
                assistant_preview="Updated css/styles.css",
                iterations=3,
                files_modified=["css/styles.css"],
            )
            append_turn_memory(ws, rec)
            summary = load_project_memory_summary(ws)
            self.assertIn("fix theme toggle", summary)
            self.assertIn("theme toggle", summary)
            refresh_north_star(ws)
            north = (ws / ".local-agent" / "project_memory" / "project_memory.md").read_text(
                encoding="utf-8"
            )
            self.assertIn("Current focus", north)
            self.assertIn("css/styles.css", north)

    def test_clear_turn_history_keeps_manual_notes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            rec = TurnMemoryRecord(
                session_id="abc12345",
                user_text="fix contrast on h1",
                mode_label="ACT",
                finished=False,
                error="Built-in browser smoke still failing",
                assistant_preview="",
                iterations=5,
                files_modified=["css/styles.css"],
            )
            append_turn_memory(ws, rec)
            north_path = ws / ".local-agent" / "project_memory" / "project_memory.md"
            north_path.write_text(
                north_path.read_text(encoding="utf-8") + "Prefer Poppins font.\n", encoding="utf-8"
            )
            self.assertEqual(clear_turn_history(ws), 1)
            summary = load_project_memory_summary(ws)
            self.assertNotIn("fix contrast on h1", summary)
            self.assertNotIn("smoke still failing", summary)
            self.assertIn("Prefer Poppins font.", north_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()