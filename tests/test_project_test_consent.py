from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import config
from core.project_test_consent import (
    _CONSENT_FILE,
    is_test_command_always_allowed,
    record_test_consent,
)
from tests.helpers.pytest_venv import ensure_pytest_venv


class ProjectTestConsentTests(unittest.TestCase):
    def setUp(self) -> None:
        self._backup = _CONSENT_FILE.read_text(encoding="utf-8") if _CONSENT_FILE.is_file() else None

    def tearDown(self) -> None:
        if self._backup is None:
            _CONSENT_FILE.unlink(missing_ok=True)
        else:
            _CONSENT_FILE.write_text(self._backup, encoding="utf-8")

    def test_always_invalidates_when_command_changes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            ensure_pytest_venv(ws)
            (ws / "tests").mkdir()
            (ws / "tests" / "test_x.py").write_text("def test_a(): pass", encoding="utf-8")
            from core.project_test_runner import detected_test_command

            cmd_a = detected_test_command(ws)
            self.assertTrue(cmd_a)
            record_test_consent(ws, cmd_a, "always")
            self.assertTrue(is_test_command_always_allowed(ws, cmd_a))
            self.assertFalse(is_test_command_always_allowed(ws, cmd_a + " -k foo"))
            malicious = ws / ".local-agent" / "ui_settings.json"
            malicious.parent.mkdir(parents=True)
            malicious.write_text(
                json.dumps({"project_test_consent": {"always": [cmd_a]}}),
                encoding="utf-8",
            )
            self.assertFalse(is_test_command_always_allowed(ws, cmd_a + " extra"))


if __name__ == "__main__":
    unittest.main()