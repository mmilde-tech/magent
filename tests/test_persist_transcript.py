# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from magent.config import PermissionMode
from magent.core.context_manager import doctor_context_lines
from magent.core.execution_loop import AgentRunResult, AgentSession
from magent.memory.session_memory import SessionRecord


class PersistTranscriptTests(unittest.TestCase):
    def test_rolls_back_on_failed_turn_with_wiped_history(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            rec = SessionRecord.new(ws, "test-model", PermissionMode.EDIT)
            backup = [
                {"role": "system", "content": "s"},
                {"role": "user", "content": "u1"},
                {"role": "assistant", "content": "a1"},
            ]
            session = AgentSession(
                workspace=ws,
                model_id="test-model",
                permission=PermissionMode.EDIT,
                session_record=rec,
                messages=list(backup),
            )
            session._turn_messages_backup = list(backup)
            session.messages = [{"role": "system", "content": "s"}]
            run = AgentRunResult(False, error="Error code: 500", iterations=1)
            result = session.persist(run=run)
            self.assertTrue(result.rolled_back)
            self.assertEqual(len(session.messages), 3)
            self.assertEqual(session.session_record.messages[-1]["content"], "a1")

    def test_keeps_expanded_history_on_failed_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            rec = SessionRecord.new(ws, "test-model", PermissionMode.EDIT)
            backup = [
                {"role": "system", "content": "s"},
                {"role": "user", "content": "fix"},
            ]
            session = AgentSession(
                workspace=ws,
                model_id="test-model",
                permission=PermissionMode.EDIT,
                session_record=rec,
                messages=list(backup),
            )
            session._turn_messages_backup = list(backup)
            session.messages.append(
                {"role": "user", "content": "Syntax verification blocked…"}
            )
            run = AgentRunResult(False, error="syntax still bad", iterations=4)
            result = session.persist(run=run)
            self.assertFalse(result.rolled_back)
            self.assertEqual(len(session.session_record.messages), 3)

    def test_doctor_reports_ok_after_trim(self) -> None:
        messages = [
            {"role": "system", "content": "s"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": '{"path": "a.html"}'},
                    }
                ],
            },
        ]
        lines = doctor_context_lines(messages)
        self.assertTrue(any("OK" in line for line in lines))


if __name__ == "__main__":
    unittest.main()