# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent.config import PermissionMode
from magent.core.execution_loop import AgentRunResult, AgentSession
from magent.memory.project_history import _history_path


class ProjectMemoryTouchedTests(unittest.TestCase):
    @patch("magent.core.execution_loop.create_lm_studio_client", return_value=MagicMock())
    def test_history_uses_turn_touched_not_backup_tail(self, _c) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "only-this.css").write_text("x", encoding="utf-8")
            session = AgentSession(
                workspace=ws,
                model_id="m",
                permission=PermissionMode.EDIT,
            )
            session.last_turn_touched = {"only-this.css"}
            session.record_turn_to_project_memory(
                "tweak colors",
                AgentRunResult(True, assistant_text="ok", iterations=1),
            )
            hist = _history_path(ws).read_text(encoding="utf-8")
            self.assertIn("only-this.css", hist)


if __name__ == "__main__":
    unittest.main()