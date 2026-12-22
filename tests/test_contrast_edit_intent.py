import unittest
from pathlib import Path
import tempfile

from magent.core.intent_signals import (
    turn_contrast_edit_suffix,
    user_contrast_edit_task,
    user_scoped_edit_turn,
    user_wants_smoke_driven_fixes,
    user_web_repair_turn,
)


class SurgicalVisualEditIntentTests(unittest.TestCase):
    def test_generic_section_cards(self) -> None:
        for msg in (
            "fix the contrast cards and background on Performance Metrics section",
            "improve pricing section card colors in dark mode",
            "adjust footer background and text contrast",
            "make the hero banner more readable",
            "update #sidebar border and background colors",
            "tweak .pricing-card foreground in styles.css",
        ):
            with self.subTest(msg=msg):
                self.assertTrue(
                    user_contrast_edit_task(msg),
                    msg,
                )
                self.assertTrue(user_scoped_edit_turn(msg))
                self.assertFalse(user_wants_smoke_driven_fixes(msg))

    def test_suffix_uses_user_selectors_not_hardcoded(self) -> None:
        msg = "fix contrast on .feature-tile in scss/theme.scss"
        suffix = turn_contrast_edit_suffix(msg)
        self.assertIn(".feature-tile", suffix)
        self.assertIn("theme.scss", suffix)
        self.assertIn("surgical visual edit", suffix.lower())
        self.assertNotIn("metric-card", suffix.lower())

    def test_quoted_label_hint(self) -> None:
        msg = 'improve contrast for the "Contact Us" form fields'
        suffix = turn_contrast_edit_suffix(msg)
        self.assertIn("Contact Us", suffix)
        self.assertIn("search_in_files", suffix)

    def test_theme_toggle_still_smoke(self) -> None:
        self.assertFalse(user_contrast_edit_task("fix theme toggle contrast"))
        self.assertTrue(user_wants_smoke_driven_fixes("fix theme toggle contrast"))

    def test_explicit_smoke_stays_smoke(self) -> None:
        msg = "run smoke test and fix contrast"
        self.assertFalse(user_contrast_edit_task(msg))
        self.assertTrue(user_wants_smoke_driven_fixes(msg))

    def test_visual_edit_not_web_repair(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>", encoding="utf-8")
            msg = "fix input field colors in styles.css"
            self.assertTrue(user_contrast_edit_task(msg, ws))
            self.assertFalse(user_web_repair_turn(msg, ws))

    def test_pure_qa_not_surgical_edit(self) -> None:
        self.assertFalse(user_contrast_edit_task("what is WCAG contrast?"))


if __name__ == "__main__":
    unittest.main()