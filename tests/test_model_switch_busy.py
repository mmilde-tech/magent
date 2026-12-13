# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from config import PermissionMode
from core.execution_loop import AgentSession
from core.model_switch import switch_session_model


class ModelSwitchBusyTests(unittest.TestCase):
    def test_refuses_switch_while_turn_running(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            session = AgentSession(
                workspace=Path(td),
                model_id="test-model",
                permission=PermissionMode.EDIT,
            )
            session.active_turns = 1
            err = switch_session_model(session, "other-model")
            self.assertIsNotNone(err)
            self.assertIn("turn is running", err or "")


if __name__ == "__main__":
    unittest.main()