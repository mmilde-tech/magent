# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

from tools.web_coherence import lint_web_coherence


class WebCoherenceThemeTests(unittest.TestCase):
    def test_theme_icons_mismatch_reported(self) -> None:
        html = '<body><button id="theme-toggle">🌙</button></body>'
        js = """
        const btn = document.getElementById('theme-toggle');
        const sunIcon = document.querySelector('.sun-icon');
        const moonIcon = document.querySelector('.moon-icon');
        if (btn && sunIcon && moonIcon) { btn.addEventListener('click', () => {}); }
        """
        issues = lint_web_coherence(
            html_parts=[("index.html", html)],
            js_parts=[("js/demo.js", js)],
            css_parts=[],
        )
        self.assertTrue(any("sun-icon" in i.lower() for i in issues))


if __name__ == "__main__":
    unittest.main()