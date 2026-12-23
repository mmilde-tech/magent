import unittest

from magent.interface.thinking_spinner import SPINNER_FRAMES, busy_status_markup, spinner_frame, verb_for_tool


class ThinkingSpinnerTests(unittest.TestCase):
    def test_frames_cycle(self):
        n = len(SPINNER_FRAMES)
        self.assertEqual(spinner_frame(0), spinner_frame(n))
        self.assertNotEqual(spinner_frame(0), spinner_frame(1))

    def test_markup_has_elapsed_and_hint(self):
        m = busy_status_markup(3, 12.9, " · 2 queued")
        self.assertIn("Working…", m)
        self.assertIn("12s · 2 queued", m)

    def test_hint_and_verb(self):
        m = busy_status_markup(0, 3, "", "Reading")
        self.assertIn("Reading…", m)
        self.assertIn("esc to interrupt", m)

    def test_detail_is_kept(self):
        m = busy_status_markup(0, 3, "", "Thinking", "Step 2 · 340 tok · 18 tok/s")
        self.assertIn("Step 2 · 340 tok · 18 tok/s", m)
        self.assertTrue(m.index("Thinking") < m.index("Step 2"))

    def test_verb_for_tool(self):
        self.assertEqual(verb_for_tool("read_file"), "Reading")
        self.assertEqual(verb_for_tool("edit_file"), "Editing")
        self.assertEqual(verb_for_tool("run_tests"), "Verifying")
        self.assertEqual(verb_for_tool("web_search"), "Researching")
        self.assertEqual(verb_for_tool("something_new"), "Working")

    def test_negative_elapsed_clamped(self):
        self.assertIn(" 0s", busy_status_markup(0, -5))


if __name__ == "__main__":
    unittest.main()
