# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest

from magent.core.smoke_guidance import smoke_fix_scope_guidance
from magent.tools.web_smoke_vision import vision_failure_blocks_smoke


class SmokeGuidanceTests(unittest.TestCase):
    def test_scope_mentions_no_invented_bugs(self) -> None:
        g = smoke_fix_scope_guidance("fix accordion only")
        self.assertIn("ONLY what the failure", g)
        self.assertIn("transparent", g.lower())

    def test_vision_transparent_heading_advisory(self) -> None:
        self.assertFalse(
            vision_failure_blocks_smoke(
                "h1 is on a transparent background, heading text color issue"
            )
        )

    def test_vision_unreadable_blocks(self) -> None:
        self.assertTrue(
            vision_failure_blocks_smoke("Body text is unreadable on dark background")
        )


if __name__ == "__main__":
    unittest.main()