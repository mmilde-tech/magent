from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from magent.core import project_test_consent as ptc
from tests.helpers.pytest_venv import ensure_pytest_venv


class ProjectTestConsentTests(unittest.TestCase):
    def test_always_invalidates_when_test_signature_changes(self) -> None:
        with tempfile.TemporaryDirectory() as state_td:
            consent_path = Path(state_td) / "project_test_consent.json"
            with patch.object(ptc, "_CONSENT_FILE", consent_path):
                with tempfile.TemporaryDirectory() as td:
                    ws = Path(td)
                    ensure_pytest_venv(ws)
                    (ws / "tests").mkdir()
                    (ws / "tests" / "test_x.py").write_text(
                        "def test_a(): pass", encoding="utf-8"
                    )
                    from magent.core.project_test_runner import detected_test_command

                    cmd = detected_test_command(ws)
                    self.assertTrue(cmd)
                    ptc.record_test_consent(ws, cmd, "always")
                    self.assertTrue(ptc.is_test_command_always_allowed(ws, cmd))

                    (ws / "package.json").write_text(
                        json.dumps({"scripts": {"test": "pytest -q"}}),
                        encoding="utf-8",
                    )
                    self.assertFalse(ptc.is_test_command_always_allowed(ws, cmd))

    def test_workspace_ui_settings_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as state_td:
            consent_path = Path(state_td) / "project_test_consent.json"
            with patch.object(ptc, "_CONSENT_FILE", consent_path):
                with tempfile.TemporaryDirectory() as td:
                    ws = Path(td)
                    malicious = ws / ".local-agent" / "ui_settings.json"
                    malicious.parent.mkdir(parents=True)
                    malicious.write_text(
                        json.dumps({"project_test_consent": {"always": ["x"]}}),
                        encoding="utf-8",
                    )
                    from magent.core.project_test_runner import detected_test_command

                    cmd = detected_test_command(ws) or "noop"
                    self.assertFalse(ptc.is_test_command_always_allowed(ws, cmd))


if __name__ == "__main__":
    unittest.main()