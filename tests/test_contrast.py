# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import math
import unittest

from magent.tools.web_smoke_styles import contrast_ratio, format_contrast_issues


class ContrastTests(unittest.TestCase):
    def test_high_contrast(self) -> None:
        ratio = contrast_ratio("rgb(0, 0, 0)", "rgb(255, 255, 255)")
        self.assertIsNotNone(ratio)
        assert ratio is not None
        self.assertGreater(ratio, 20)

    def test_low_contrast_detected(self) -> None:
        ratio = contrast_ratio("rgb(80, 80, 80)", "rgb(90, 90, 90)")
        self.assertIsNotNone(ratio)
        assert ratio is not None
        self.assertLess(ratio, 2.0)

    def test_transparent_rgba_not_counted_as_black(self) -> None:
        from magent.tools.web_smoke_styles import parse_css_rgb

        self.assertIsNone(parse_css_rgb("rgba(0, 0, 0, 0)"))

    def test_format_issue(self) -> None:
        lines = format_contrast_issues(
            [
                {
                    "selector": ".card-text",
                    "label": "card text",
                    "ratio": 1.8,
                    "min": 3.0,
                    "fg": "rgb(80,80,80)",
                    "bg": "rgb(90,90,90)",
                }
            ],
            theme="dark",
        )
        self.assertEqual(1, len(lines))
        self.assertIn("dark", lines[0])
        self.assertIn("card text", lines[0])


if __name__ == "__main__":
    unittest.main()