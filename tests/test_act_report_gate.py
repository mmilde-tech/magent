from __future__ import annotations

import unittest

from magent.core.act_report_gate import act_report_nudge, missing_act_report_sections


class ActReportGateTests(unittest.TestCase):
    def test_detects_missing_sections(self) -> None:
        missing = missing_act_report_sections("Fixed the bug in main.py.")
        self.assertIn("root cause", missing)
        self.assertTrue(act_report_nudge(missing).startswith("Before finishing"))


if __name__ == "__main__":
    unittest.main()