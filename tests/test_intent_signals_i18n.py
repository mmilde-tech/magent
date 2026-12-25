# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.core import intent_signals
from magent.core.turn_integrity import (
    delivery_gate_issues,
    user_expects_entry_html_edit,
    user_explore_read_intent,
    user_fix_intent,
    user_visual_qa_intent,
)


class IntentSignalsI18nTests(unittest.TestCase):
    def test_bulgarian_page_row(self) -> None:
        msg = "Добави още един ред в таблицата на страницата"
        self.assertTrue(user_expects_entry_html_edit(msg))

    def test_german_add_card(self) -> None:
        msg = "Füge eine weitere Karte zur Seite hinzu"
        self.assertTrue(intent_signals.user_expects_entry_page_delivery(msg))

    def test_structural_markup_without_english(self) -> None:
        msg = 'в <div class="card"></div> добави още един ред'
        self.assertTrue(intent_signals.user_has_edit_intent(msg))

    def test_path_only_not_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "css").mkdir()
            (ws / "css/a.css").write_text("{}", encoding="utf-8")
            msg = "css/a.css — да промениш margin"
            self.assertTrue(intent_signals.user_has_edit_intent(msg, workspace=ws))
            self.assertFalse(user_explore_read_intent(msg, workspace=ws))

    def test_pure_question_path_is_read(self) -> None:
        self.assertTrue(
            user_explore_read_intent("What does index.html do?", workspace=Path("."))
        )

    def test_bulgarian_fix_intent(self) -> None:
        self.assertTrue(user_fix_intent("поправи грешката в js/app.js"))

    def test_symptom_only_bug_report_is_fix_intent(self) -> None:
        self.assertTrue(
            user_fix_intent("The counter doesn't reset when I click reset.")
        )
        self.assertTrue(
            user_fix_intent("The cart total is wrong when a coupon is applied")
        )

    def test_review_with_cleanup_is_edit_not_read_only(self) -> None:
        from magent.core.intent_signals import user_has_edit_intent, user_read_only_intent

        msg = "Review the checkout flow and clean up the duplicated code"
        self.assertFalse(user_read_only_intent(msg))
        self.assertTrue(user_has_edit_intent(msg))

    def test_review_probe_symptom_reports(self) -> None:
        self.assertTrue(
            user_fix_intent(
                "When I submit the form the page reloads and the data is lost"
            )
        )
        self.assertTrue(
            user_fix_intent("users say the dropdown menu closes immediately on mobile")
        )
        self.assertTrue(
            user_fix_intent(
                "Why does the total in the cart show NaN after removing an item? Please fix it."
            )
        )

    def test_bulgarian_visual_qa(self) -> None:
        self.assertTrue(user_visual_qa_intent("провери контраста на .card"))

    def test_delivery_gate_non_english_page_task(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html><body></body></html>", encoding="utf-8")
            issues = delivery_gate_issues(
                user_text="Добави още една карта на страницата",
                assistant_text="Готово.",
                touched_paths={"css/styles.css"},
                workspace=ws,
                file_digests_before={},
            )
            self.assertTrue(any("index.html was not edited" in i for i in issues))

    def test_html_snippet_triggers_delivery(self) -> None:
        msg = "In <section id=\"hero\"> add one more button"
        self.assertTrue(user_expects_entry_html_edit(msg))


if __name__ == "__main__":
    unittest.main()