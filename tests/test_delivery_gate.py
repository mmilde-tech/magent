# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.turn_integrity import (
    assistant_cites_backup_snapshot,
    delivery_gate_issues,
    html_paths_referenced_in_user_message,
    snapshot_file_digests_for_delivery,
    snapshot_html_digests_for_delivery,
    user_named_file_paths,
    user_expects_entry_html_edit,
    user_expects_html_file_edits,
    user_expects_index_html_edit,
)


class DeliveryGateTests(unittest.TestCase):
    def test_user_expects_index_on_card_task(self) -> None:
        self.assertTrue(user_expects_index_html_edit("add two more cards to the test page"))

    def test_generic_markup_without_card_keyword(self) -> None:
        self.assertTrue(user_expects_entry_html_edit("add another row to the table on the page"))

    def test_backup_cite_detected(self) -> None:
        text = "Updated backups/c75d536849a3/20261114_174242/index.html"
        self.assertTrue(assistant_cites_backup_snapshot(text))

    def test_css_only_without_index_fails_when_page_requested(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "css").mkdir(parents=True, exist_ok=True)
            (ws / "css/tokens.css").write_text(":root {}", encoding="utf-8")
            prompt = (
                "Build index.html and css/tokens.css. Page layout with buttons and cards."
            )
            issues = delivery_gate_issues(
                user_text=prompt,
                assistant_text="Tokens ready.",
                touched_paths={"css/tokens.css", "css/components.css", "js/demo.js"},
                workspace=ws,
                file_digests_before={},
            )
            self.assertTrue(any("index.html" in i and "missing" in i for i in issues))

    def test_css_only_touch_fails_delivery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(
                "<html><body><div class='card'></div></body></html>",
                encoding="utf-8",
            )
            issues = delivery_gate_issues(
                user_text="add a fourth card to the page",
                assistant_text="Done.",
                touched_paths={"css/styles.css", "js/scripts.js"},
                workspace=ws,
                html_digests_before=snapshot_html_digests_for_delivery(
                    ws, "add a fourth card to the page"
                ),
            )
            self.assertTrue(any("index.html was not edited" in i for i in issues))

    def test_named_html_must_be_touched(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "about.html").write_text("<html><body>hi</body></html>", encoding="utf-8")
            issues = delivery_gate_issues(
                user_text="update the title in about.html please",
                assistant_text="Done.",
                touched_paths={"css/styles.css"},
                workspace=ws,
                html_digests_before={},
            )
            self.assertTrue(any("about.html" in i and "not edited" in i for i in issues))

    def test_no_op_html_edit_fails_delivery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            body = "<html><body><p>same</p></body></html>"
            (ws / "index.html").write_text(body, encoding="utf-8")
            before = snapshot_html_digests_for_delivery(ws, "change index.html title")
            issues = delivery_gate_issues(
                user_text="change index.html title",
                assistant_text="Updated.",
                touched_paths={"index.html"},
                workspace=ws,
                html_digests_before=before,
            )
            self.assertTrue(any("bytes are unchanged" in i for i in issues))

    def test_read_only_html_name_no_delivery(self) -> None:
        self.assertFalse(user_expects_html_file_edits("explain what index.html does"))

    def test_html_paths_referenced_finds_loose_name(self) -> None:
        found = html_paths_referenced_in_user_message("change about.html header")
        self.assertIn("about.html", found)

    def test_named_css_must_be_touched(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "css").mkdir()
            (ws / "css/styles.css").write_text("body{}", encoding="utf-8")
            issues = delivery_gate_issues(
                user_text="darken the primary button in css/styles.css",
                assistant_text="Done.",
                touched_paths={"index.html"},
                workspace=ws,
                file_digests_before={},
            )
            self.assertTrue(any("css/styles.css" in i and "not edited" in i for i in issues))

    def test_named_css_no_op_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "css").mkdir()
            css = "body { color: #111; }"
            (ws / "css/styles.css").write_text(css, encoding="utf-8")
            before = snapshot_file_digests_for_delivery(ws, "update css/styles.css colors")
            issues = delivery_gate_issues(
                user_text="update css/styles.css colors",
                assistant_text="Updated.",
                touched_paths={"css/styles.css"},
                workspace=ws,
                file_digests_before=before,
            )
            self.assertTrue(any("bytes are unchanged" in i for i in issues))

    def test_user_named_file_paths_resolves_existing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "js").mkdir()
            (ws / "js/scripts.js").write_text("console.log(1)", encoding="utf-8")
            found = user_named_file_paths("fix js/scripts.js click handler", ws)
            self.assertIn("js/scripts.js", found)


if __name__ == "__main__":
    unittest.main()