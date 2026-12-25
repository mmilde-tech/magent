import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent.config import PermissionMode
from magent.core.execution_loop import AgentSession
from magent.core.plan_checklist import MAX_PLAN_STEPS, MAX_STEP_CHARS, parse_plan_checklist
from tests.harness.capture_ui import CaptureUI
from tests.harness.fake_llm import make_chat_completion, make_tool_call


class PlanChecklistTests(unittest.TestCase):
    def test_checkboxes_done_and_open(self) -> None:
        text = "# Plan\n- [x] Read the docs\n- [ ] Write **the** `module`\n* [X] Add tests\n1. [ ] Ship"
        self.assertEqual(
            parse_plan_checklist(text),
            [
                {"text": "Read the docs", "done": True},
                {"text": "Write the module", "done": False},
                {"text": "Add tests", "done": True},
                {"text": "Ship", "done": False},
            ],
        )

    def test_checkboxes_win_over_plain_bullets(self) -> None:
        text = "Notes:\n- context line\n- [ ] Real step"
        self.assertEqual(parse_plan_checklist(text), [{"text": "Real step", "done": False}])

    def test_plain_bullets_fallback_all_open(self) -> None:
        text = "1. Scaffold\n2. Build UI\n- Verify"
        self.assertEqual(
            [s["text"] for s in parse_plan_checklist(text)], ["Scaffold", "Build UI", "Verify"]
        )
        self.assertFalse(any(s["done"] for s in parse_plan_checklist(text)))

    def test_empty_and_prose(self) -> None:
        self.assertEqual(parse_plan_checklist(""), [])
        self.assertEqual(parse_plan_checklist("Just a sentence."), [])

    def test_caps_steps_and_length(self) -> None:
        text = "\n".join(f"- [ ] step {i}" for i in range(40))
        self.assertEqual(len(parse_plan_checklist(text)), MAX_PLAN_STEPS)
        long = parse_plan_checklist("- [ ] " + "a" * 500)[0]["text"]
        self.assertEqual(len(long), MAX_STEP_CHARS)
        self.assertTrue(long.endswith("…"))


class _PlanUI(CaptureUI):
    def __init__(self) -> None:
        super().__init__()
        self.plans: list[list[dict]] = []

    def plan_update(self, steps: list[dict]) -> None:
        self.plans.append(steps)


@patch("magent.core.execution_loop.lmstudio.llm_detail", return_value=None)
@patch("magent.core.execution_loop.lmstudio.ensure_model_loaded")
@patch("magent.core.execution_loop.lmstudio.reconcile_model_choice", return_value=("fake-model", None))
@patch("magent.core.execution_loop.create_lm_studio_client", return_value=MagicMock())
class PlanUpdateUiTests(unittest.TestCase):
    def test_update_plan_pushes_steps_to_ui(self, *_mocks) -> None:
        scripted = [
            make_chat_completion(
                "",
                [make_tool_call("update_plan", {"action": "set", "text": "- [x] Read\n- [ ] Edit"})],
            ),
            make_chat_completion("Plan written."),
        ]

        def _next_chat(*_args, **_kwargs):
            return scripted.pop(0) if scripted else make_chat_completion("")

        with patch("magent.core.execution_loop.complete_chat", side_effect=_next_chat), \
                tempfile.TemporaryDirectory() as td:
            session = AgentSession(
                workspace=Path(td),
                model_id="fake-model",
                permission=PermissionMode.EDIT,
                streaming=False,
            )
            ui = _PlanUI()
            session.run_turn("plan the refactor of the parser module", ui)
        self.assertEqual(
            ui.plans,
            [[{"text": "Read", "done": True}, {"text": "Edit", "done": False}]],
        )


if __name__ == "__main__":
    unittest.main()
