# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""A large code draft left in .local-agent/ is flagged before the turn ends."""

import tempfile
import unittest
from pathlib import Path

from core.turn_budget import unused_drafts

DRAFT = "".join(f"const planet{i} = makePlanet({i});\n" for i in range(120))


class UnusedDraftTests(unittest.TestCase):
    def test_draft_flagged_until_it_is_in_the_project(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / ".local-agent").mkdir()
            (ws / ".local-agent" / "part2.js").write_text(DRAFT, encoding="utf-8")
            (ws / "app.js").write_text("import x from 'y';\n", encoding="utf-8")
            touched = {".local-agent/part2.js", "app.js"}
            self.assertEqual(unused_drafts(ws, touched), [".local-agent/part2.js (120 lines)"])
            (ws / "app.js").write_text("import x from 'y';\n" + DRAFT, encoding="utf-8")
            self.assertEqual(unused_drafts(ws, touched), [])

    def test_small_probes_notes_and_old_drafts_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / ".local-agent").mkdir()
            (ws / ".local-agent" / "probe.js").write_text("console.log(1);\n" * 5, encoding="utf-8")
            (ws / ".local-agent" / "plan.md").write_text(DRAFT, encoding="utf-8")
            (ws / ".local-agent" / "old.js").write_text(DRAFT, encoding="utf-8")
            self.assertEqual(unused_drafts(ws, {".local-agent/probe.js", ".local-agent/plan.md"}), [])


if __name__ == "__main__":
    unittest.main()
