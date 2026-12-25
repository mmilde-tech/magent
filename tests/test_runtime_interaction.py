from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.tools.runtime_assertions import _playwright_missing, _script, normalize_step, tool_verify_runtime

_PAGE = """<!doctype html><html><head><title>T</title></head><body style="margin:0">
<div id="b" style="position:absolute;left:20px;top:20px;width:40px;height:40px"></div>
<script>
let log = [], d = null; const b = document.getElementById('b');
b.onmouseenter = () => log.push('hover');
b.onpointerdown = e => { d = [e.clientX, b.offsetLeft]; };
onpointermove = e => { if (d) b.style.left = d[1] + e.clientX - d[0] + 'px'; };
onpointerup = e => { d = null; log.push(e.shiftKey ? 'shift' : 'plain'); };
onkeydown = e => { log.push(e.key); console.log('key ' + e.key); };
</script></body></html>"""


class StepShapeTests(unittest.TestCase):
    def test_bare_expression_keeps_its_value(self) -> None:
        self.assertEqual(_script("window.x"), "window.x")
        self.assertEqual(_script("() => 1"), "() => 1")
        self.assertEqual(_script("return 1"), "() => { return 1 }")

    def test_typed_forms(self) -> None:
        self.assertEqual(
            normalize_step({"type": "press", "key": "Delete"}),
            {"press": {"selector": None, "key": "Delete"}},
        )
        self.assertEqual(
            normalize_step({"type": "drag", "selector": "#b", "dx": 5}),
            {"drag": {"selector": "#b", "dx": 5}},
        )


@unittest.skipIf(_playwright_missing(), "Playwright Chromium not installed")
class InteractionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        (self.ws / "index.html").write_text(_PAGE, encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_steps(self, *steps: dict) -> dict:
        return tool_verify_runtime(self.ws, "index.html", list(steps))

    def test_drag_press_hover_and_returned_values(self) -> None:
        out = self.run_steps(
            {"hover": "#b"},
            {"drag": {"selector": "#b", "dx": 30, "dy": 0}},
            {"drag": {"from": "#b", "to": [200, 40], "modifiers": ["Shift"]}},
            {"press": "Delete"},
            {"evaluate": "({left: b.offsetLeft, log})"},
            {"assert_evaluate": {"expression": "document.title === 'T'"}},
        )
        self.assertTrue(out["passed"], out)
        self.assertEqual(
            out["values"],
            [{"step": 5, "value": '{"left": 180, "log": ["hover", "plain", "Shift", "shift", "Delete"]}'}],
        )
        self.assertEqual(out["console"], ["log: key Shift", "log: key Delete"])

    def test_failures_are_explained(self) -> None:
        wrong = self.run_steps({"assert_evaluate": {"expression": "b.offsetLeft === 5", "message": "left"}})
        self.assertIn("left (got false)", wrong["failures"][0])
        thrown = self.run_steps({"evaluate": "nothere()"})
        self.assertFalse(thrown["passed"])
        self.assertIn("nothere is not defined", thrown["failures"][0])
        self.assertTrue(self.run_steps({"drag": {"selector": "#b"}})["step_format_error"])

    def generated_check(self, body: str) -> dict:
        from magent.tools.runtime_verify_bootstrap import build_suite_from_discovery, discover_web_behaviors

        page = f"<!doctype html><html><head><title>T</title></head><body>{body}</body></html>"
        (self.ws / "index.html").write_text(page, encoding="utf-8")
        return self.run_steps(*build_suite_from_discovery(discover_web_behaviors(self.ws))["steps"])

    def test_generated_check_accepts_pages_without_text(self) -> None:
        for body in (
            '<canvas id="c" width="300" height="200" style="position:absolute"></canvas>',
            '<button id="go">Go</button>',
            '<div id="app"><svg width="50" height="50"></svg></div>',
            "<p>A plain page with enough text.</p>",
        ):
            out = self.generated_check(body)
            self.assertTrue(out["passed"], (body, out))

    def test_generated_check_still_fails_blank_and_crashed_pages(self) -> None:
        for body in (
            "<div></div>",
            '<canvas width="300" height="200" style="display:none"></canvas>',
            '<canvas width="300" height="200"></canvas><script>nothere();</script>',
        ):
            self.assertFalse(self.generated_check(body)["passed"], body)


if __name__ == "__main__":
    unittest.main()
