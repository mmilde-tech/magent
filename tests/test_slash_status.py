# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from magent.config import PermissionMode
from magent.core.execution_loop import AgentSession
from magent.interface.commands import handle_slash_command


class SlashStatusTests(unittest.TestCase):
    def test_status_does_not_crash_without_hitting_server_branch(self) -> None:
        """Regression: local import lmstudio in /server made /status UnboundLocalError."""
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            session = AgentSession(
                workspace=ws,
                model_id="test-model",
                permission=PermissionMode.EDIT,
            )
            ui = MagicMock()
            ui.status = MagicMock()
            ui.error = MagicMock()
            result = handle_slash_command("/status", session=session, ui=ui)
            self.assertTrue(result.handled)
            self.assertGreater(ui.status.call_count, 3)


if __name__ == "__main__":
    unittest.main()