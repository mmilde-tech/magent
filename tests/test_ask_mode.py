# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.core.agent_mode import activate_act, current_mode_key, mode_status_line, set_agent_mode, toggle_ask
from magent.core.conversation import ASK_MODE_ADDON, build_system_prompt_for_turn
from magent.core.execution_loop import AgentSession
from magent.core.tool_registry import (
    ASK_MODE_TOOL_NAMES,
    WEB_SEARCH_TOOL_NAMES,
    ToolContext,
    execute_tool,
    openai_tool_schemas,
)


class AskModeTests(unittest.TestCase):
    def test_ask_tool_list_excludes_writes(self) -> None:
        names = {s["function"]["name"] for s in openai_tool_schemas(ask_only=True)}
        self.assertIn("read_file", names)
        self.assertIn("run_web_smoke", names)
        self.assertNotIn("edit_file", names)
        self.assertNotIn("run_terminal", names)
        # Web tools (read-only) follow the internet switch; see tests/test_internet.py.
        # Figma plugin tools depend on the machine (MAGENT_FIGMA_ROOT); Ask keeps only its read tools.
        from magent.core.figma_catalog import READ_TOOLS

        figma = {n for n in names if n.startswith("figma_")}
        self.assertLessEqual(figma, READ_TOOLS)
        self.assertEqual(names - WEB_SEARCH_TOOL_NAMES - figma, ASK_MODE_TOOL_NAMES)

    def test_execute_tool_blocks_edit_in_ask_context(self) -> None:
        ctx = ToolContext(
            workspace=Path("."),
            permission=PermissionMode.READ_ONLY,
            ask_only=True,
        )
        result = execute_tool(
            "edit_file",
            json.dumps({"path": "a.txt", "old_string": "x", "new_string": "y"}),
            ctx,
        )
        self.assertFalse(result["success"])
        self.assertIn("ASK mode", result["error"])

    def test_ask_mode_permission_stash(self) -> None:
        session = AgentSession(
            workspace=Path("."),
            model_id="test",
            permission=PermissionMode.FULL,
        )
        toggle_ask(session, ["on"])
        self.assertTrue(session.ask_mode)
        self.assertEqual(session.permission, PermissionMode.READ_ONLY)
        self.assertEqual(session.permission_stash, PermissionMode.FULL)
        activate_act(session)
        self.assertFalse(session.ask_mode)
        self.assertEqual(session.permission, PermissionMode.FULL)

    def test_system_prompt_includes_ask_addon(self) -> None:
        prompt = build_system_prompt_for_turn(
            Path("."),
            PermissionMode.READ_ONLY,
            asking=True,
        )
        self.assertIn(ASK_MODE_ADDON.strip()[:40], prompt)

    def test_prompt_states_build_capability(self) -> None:
        # "Can you build X?" must not be answered as out of scope (seen in Ask + read-only).
        for asking in (True, False):
            prompt = build_system_prompt_for_turn(
                Path("."), PermissionMode.READ_ONLY, asking=asking
            )
            self.assertIn("You can build any software", prompt)
            self.assertIn("Never call a task outside your scope", prompt)
            self.assertNotIn("coding assistant", prompt)
        ask_prompt = build_system_prompt_for_turn(
            Path("."), PermissionMode.READ_ONLY, asking=True
        )
        self.assertIn("not what you can build", ask_prompt)

    def test_mode_status_line(self) -> None:
        session = AgentSession(workspace=Path("."), model_id="t", permission=PermissionMode.EDIT)
        self.assertIn("ACT", mode_status_line(session))
        toggle_ask(session, ["on"])
        self.assertIn("ASK", mode_status_line(session))

    def test_update_plan_write_blocked_in_agent_ask_not_permission(self) -> None:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            ws = Path(tmp)
            ctx = ToolContext(
                workspace=ws,
                permission=PermissionMode.EDIT,
                ask_only=True,
                agent_ask_mode=True,
            )
            result = execute_tool(
                "update_plan",
                json.dumps({"action": "set", "text": "- [ ] task"}),
                ctx,
            )
            self.assertFalse(result["success"])
            self.assertIn("ACT", result["error"])
            self.assertIn("hint", result)

    def test_update_plan_write_ok_in_act_edit(self) -> None:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            ws = Path(tmp)
            ctx = ToolContext(
                workspace=ws,
                permission=PermissionMode.EDIT,
                agent_ask_mode=False,
                planning_mode=False,
            )
            result = execute_tool(
                "update_plan",
                json.dumps({"action": "set", "text": "- [ ] task"}),
                ctx,
            )
            self.assertTrue(result["success"])

    def test_set_agent_mode_keys(self) -> None:
        session = AgentSession(workspace=Path("."), model_id="t", permission=PermissionMode.EDIT)
        set_agent_mode(session, "ask")
        self.assertEqual(current_mode_key(session), "ask")
        set_agent_mode(session, "plan")
        self.assertEqual(current_mode_key(session), "plan")
        set_agent_mode(session, "act")
        self.assertEqual(current_mode_key(session), "act")


if __name__ == "__main__":
    unittest.main()
