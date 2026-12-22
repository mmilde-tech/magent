from __future__ import annotations

import unittest
from unittest.mock import patch

from magent.core import lmstudio
from magent.core.lmstudio import LlmInfo


class ReconcileModelChoiceTests(unittest.TestCase):
    def test_keeps_session_model_when_another_is_loaded(self) -> None:
        llms = [
            LlmInfo(id="qwen4-35b", loaded=False),
            LlmInfo(id="qwen2.5-coder-32b", loaded=True),
        ]
        with patch.object(lmstudio, "list_llms", return_value=llms):
            model_id, note = lmstudio.reconcile_model_choice("qwen4-35b")
        self.assertEqual(model_id, "qwen4-35b")
        self.assertIsNotNone(note)
        self.assertIn("Loading qwen4-35b", note or "")
        self.assertIn("qwen2.5-coder-32b", note or "")

    def test_unknown_session_falls_back_to_sole_loaded(self) -> None:
        llms = [LlmInfo(id="qwen2.5-coder-32b", loaded=True)]
        with patch.object(lmstudio, "list_llms", return_value=llms):
            model_id, note = lmstudio.reconcile_model_choice("missing-model")
        self.assertEqual(model_id, "qwen2.5-coder-32b")


if __name__ == "__main__":
    unittest.main()