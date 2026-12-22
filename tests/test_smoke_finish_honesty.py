# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest

from magent.core.turn_completion import TurnTrustReport, assistant_text_after_disk_edits


class SmokeFinishHonestyTests(unittest.TestCase):
    def test_failed_smoke_not_claims_all_verified(self) -> None:
        trust = TurnTrustReport(web_smoke="failed")
        text = assistant_text_after_disk_edits("", trust, last_reply_detail="empty")
        self.assertIn("browser smoke still reports", text.lower())
        self.assertNotIn("verification passed", text.lower())

    def test_passed_smoke_mentions_it(self) -> None:
        trust = TurnTrustReport(web_smoke="passed")
        text = assistant_text_after_disk_edits("Done.", trust)
        self.assertIn("Browser smoke passed", text)


if __name__ == "__main__":
    unittest.main()