# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

from core.edit_file_scope import (
    parse_user_edit_file_scope,
    path_allowed_by_edit_scope,
    user_css_only_scope,
)


class EditFileScopeTests(unittest.TestCase):
    def test_css_only_phrase(self) -> None:
        scope = parse_user_edit_file_scope("Work only on css files — fix cards")
        self.assertTrue(scope.active)
        self.assertIn(".css", scope.allowed_suffixes)
        self.assertTrue(path_allowed_by_edit_scope("styles.css", scope))
        self.assertFalse(path_allowed_by_edit_scope("index.html", scope))
        self.assertTrue(user_css_only_scope("Work only on css files — fix cards"))

    def test_js_only(self) -> None:
        scope = parse_user_edit_file_scope("fix toggle — js only")
        self.assertTrue(scope.active)
        self.assertTrue(path_allowed_by_edit_scope("scripts.js", scope))
        self.assertFalse(path_allowed_by_edit_scope("styles.css", scope))

    def test_named_file_only(self) -> None:
        scope = parse_user_edit_file_scope("only edit styles.css for dark theme")
        self.assertTrue(scope.active)
        self.assertIn("styles.css", {p.lower() for p in scope.allowed_paths})
        self.assertTrue(path_allowed_by_edit_scope("styles.css", scope))
        self.assertFalse(path_allowed_by_edit_scope("other.css", scope))

    def test_forbid_html(self) -> None:
        scope = parse_user_edit_file_scope("fix cards in styles.css — do not touch html")
        self.assertTrue(scope.active)
        self.assertFalse(path_allowed_by_edit_scope("index.html", scope))
        self.assertTrue(path_allowed_by_edit_scope("styles.css", scope))

    def test_no_scope_without_cue(self) -> None:
        scope = parse_user_edit_file_scope("fix contrast on cards in dark mode")
        self.assertFalse(scope.active)

    def test_no_css_only_meta_phrase_does_not_forbid_css(self) -> None:
        scope = parse_user_edit_file_scope(
            "Fix gradients. No css-only or html-only file scope — edit scripts.js and styles.css."
        )
        self.assertFalse(scope.active, scope.summary)
        self.assertTrue(path_allowed_by_edit_scope("styles.css", scope))

    def test_no_css_still_forbids(self) -> None:
        scope = parse_user_edit_file_scope("fix layout no css changes this turn")
        self.assertTrue(scope.active)
        self.assertFalse(path_allowed_by_edit_scope("styles.css", scope))

    def test_index_html_only_if_required_not_html_scope(self) -> None:
        msg = "scripts.js + styles.css (index.html only if required)"
        scope = parse_user_edit_file_scope(msg)
        self.assertFalse(scope.active, scope.summary)
        self.assertTrue(path_allowed_by_edit_scope("scripts.js", scope))
        self.assertTrue(path_allowed_by_edit_scope("styles.css", scope))

    def test_html_only_phrase_still_scopes(self) -> None:
        scope = parse_user_edit_file_scope("fix the footer — html only this turn")
        self.assertTrue(scope.active)
        self.assertIn(".html", scope.allowed_suffixes)


if __name__ == "__main__":
    unittest.main()