# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest
from pathlib import Path

from magent.core.skills import discover_skills, ensure_skills_dirs, load_skill_body, seed_starter_skills
from magent.tools.skills_tools import (
    normalize_update_plan_args,
    tool_list_skills,
    tool_load_skill,
    tool_update_plan,
)


class SkillsTests(unittest.TestCase):
    def test_seed_and_load_verify_work(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            target = ws / "skills"
            seed_starter_skills(target)
            self.assertTrue((target / "verify-work" / "SKILL.md").is_file())
            # discover uses workspace/.local-agent/skills — mirror seed there
            ensure_skills_dirs(ws)
            names = {e.name for e in discover_skills(ws)}
            self.assertIn("verify-work", names)

    def test_web_design_baseline_skill_seeded_and_loadable(self) -> None:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            ws = Path(tmp)
            ensure_skills_dirs(ws)
            entries = {e.name: e for e in discover_skills(ws)}
            self.assertIn("web-design-baseline", entries)
            self.assertIn("design tokens", entries["web-design-baseline"].description)
            loaded = tool_load_skill(ws, "web-design-baseline")
            self.assertTrue(loaded["success"])
            self.assertIn(":root", loaded["content"])
            self.assertIn("verify-work", loaded["content"])

    def test_load_skill_tool(self) -> None:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            ws = Path(tmp)
            ensure_skills_dirs(ws)
            listed = tool_list_skills(ws)
            self.assertTrue(listed["success"])
            self.assertGreaterEqual(listed["count"], 2)
            loaded = tool_load_skill(ws, "verify-work")
            self.assertTrue(loaded["success"])
            self.assertIn("Writing a file is not evidence", loaded["content"])

    def test_update_plan(self) -> None:
        with __import__("tempfile").TemporaryDirectory() as tmp:
            ws = Path(tmp)
            r = tool_update_plan(ws, "set", text="- [ ] one\n- [ ] two")
            self.assertTrue(r["success"])
            r2 = tool_update_plan(ws, "read")
            self.assertIn("one", r2["content"])

    def test_normalize_plan_content_alias(self) -> None:
        action, text = normalize_update_plan_args(
            {"action": "set", "content": "- [ ] build solitaire"}
        )
        self.assertEqual(action, "set")
        self.assertIn("solitaire", text)

    def test_update_plan_via_registry_content_alias(self) -> None:
        from magent.core.tool_registry import ToolContext, execute_tool
        from magent.config import PermissionMode

        with __import__("tempfile").TemporaryDirectory() as tmp:
            ws = Path(tmp)
            ctx = ToolContext(
                workspace=ws,
                permission=PermissionMode.EDIT,
                agent_ask_mode=False,
                planning_mode=False,
            )
            out = execute_tool(
                "update_plan",
                __import__("json").dumps(
                    {"action": "set", "body": "- [ ] animations"}
                ),
                ctx,
            )
            self.assertTrue(out["success"])


if __name__ == "__main__":
    unittest.main()