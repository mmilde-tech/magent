# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest

from magent.core import intent_signals
from magent.core.intent_signals import (
    turn_scope_user_suffix,
    user_minimal_edit_scope,
    user_scoped_edit_turn,
    user_wants_smoke_driven_fixes,
)
from magent.core.conversation import augment_user_text_for_read_turn
from magent.core.tool_registry import EXPLORE_READ_TOOL_NAMES, openai_tool_schemas


class ReadTurnEnforcementTests(unittest.TestCase):
    def test_read_project_phrases(self) -> None:
        for msg in (
            "read the project",
            "read the project again",
            "read the simple test project",
            "go through the project and summarize",
        ):
            with self.subTest(msg=msg):
                self.assertTrue(
                    intent_signals.user_read_only_intent(msg),
                    msg,
                )

    def test_fix_request_not_read_only(self) -> None:
        self.assertFalse(
            intent_signals.user_read_only_intent(
                "read the project and fix the contrast on h1"
            )
        )

    def test_suggest_before_edit_is_read_only(self) -> None:
        for msg in (
            "read the project and suggest improvements before editing",
            "go through the codebase and propose changes before you edit anything",
            "read the project and suggest improvements",
            "review the project — no edits yet, just recommendations",
        ):
            with self.subTest(msg=msg):
                self.assertTrue(
                    intent_signals.user_read_only_intent(msg),
                    msg,
                )

    def test_immediate_edit_not_deferred_read_only(self) -> None:
        self.assertFalse(
            intent_signals.user_read_only_intent(
                "read styles.css and improve the header layout now"
            )
        )

    def test_augment_appends_suffix_once(self) -> None:
        base = "read the project"
        once = augment_user_text_for_read_turn(base)
        self.assertIn("read-only turn", once)
        self.assertEqual(augment_user_text_for_read_turn(once), once)

    def test_explore_tools_omit_smoke_by_default(self) -> None:
        names = {
            s["function"]["name"]
            for s in openai_tool_schemas(ask_only=True, include_web_smoke=False)
        }
        from magent.core.figma_catalog import READ_TOOLS
        from magent.core.tool_registry import WEB_SEARCH_TOOL_NAMES

        # Figma plugin tools depend on the machine (MAGENT_FIGMA_ROOT); read-only turns keep only its read tools.
        figma = {n for n in names if n.startswith("figma_")}
        self.assertLessEqual(figma, READ_TOOLS)
        self.assertEqual(names - WEB_SEARCH_TOOL_NAMES - figma, EXPLORE_READ_TOOL_NAMES)
        self.assertNotIn("run_web_smoke", names)

    def test_minimal_css_remove(self) -> None:
        msg = "remove the border-radius property from styles.css"
        self.assertTrue(user_minimal_edit_scope(msg))
        self.assertIn("minimal change", turn_scope_user_suffix(msg).lower())

    def test_scoped_edit_applies_to_many_tasks_not_one_fixture(self) -> None:
        for msg in (
            "improve the page header",
            "add a footer section",
            "style the contact form",
            "update the pricing cards layout",
        ):
            with self.subTest(msg=msg):
                self.assertTrue(user_scoped_edit_turn(msg))
                self.assertIn("task scope", turn_scope_user_suffix(msg).lower())
        self.assertFalse(user_scoped_edit_turn("fix theme toggle contrast"))
        self.assertTrue(user_wants_smoke_driven_fixes("fix theme toggle contrast"))
        self.assertFalse(user_wants_smoke_driven_fixes("improve accessibility contrast on buttons"))

    def test_losschart_suffix_names_targets(self) -> None:
        msg = "fix the two empty #lossChart"
        self.assertTrue(user_scoped_edit_turn(msg))
        suffix = turn_scope_user_suffix(msg)
        self.assertIn("#lossChart", suffix)
        self.assertIn("contrast", suffix.lower())
        self.assertIn("chart", suffix.lower())

    def test_smoke_available_when_explicit_qa(self) -> None:
        names = {
            s["function"]["name"]
            for s in openai_tool_schemas(ask_only=True, include_web_smoke=True)
        }
        self.assertIn("run_web_smoke", names)


if __name__ == "__main__":
    unittest.main()