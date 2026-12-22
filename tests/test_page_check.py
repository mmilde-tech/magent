# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""A blank canvas raises no error: mAgent has to measure it and tell the model why."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent.core.browser_proof import NOT_PROVEN, BrowserProof, PageCheck, check_page_before_fix
from magent.core.intent_signals import html_paths_in_message, user_requests_missing_html_path
from magent.core.turn_completion import TurnTrustReport
from magent.core.turn_gates import run_browser_proof_gate
from magent.core.turn_integrity import html_paths_referenced_in_user_message
from magent.tools.runtime_assertions import _playwright_missing, run_runtime_assertions

BUG = "Bug: the page loads without errors but there is no rendered animation on the canvas. Fix it."
HTML = '<!DOCTYPE html><html><body><canvas id="c" width="80" height="60"></canvas><script src="app.js"></script></body></html>'
DRAW_2D = """
function start() {
  const x = document.getElementById('c').getContext('2d');
  (function loop(t) { x.fillStyle = '#000'; x.fillRect(0, 0, 80, 60);
    x.fillStyle = '#fff'; x.fillRect((t || 0) / 20 % 60, 10, 20, 20); requestAnimationFrame(loop); })();
}
"""
STILL = "const x = document.getElementById('c').getContext('2d'); x.fillRect(5, 5, 20, 20);"
WEBGL_EMPTY_TEXTURE = """
const gl = document.getElementById('c').getContext('webgl2');
const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); return o; };
const p = gl.createProgram();
gl.attachShader(p, sh(gl.VERTEX_SHADER, 'attribute vec2 a; void main(){ gl_Position = vec4(a, 0., 1.); }'));
gl.attachShader(p, sh(gl.FRAGMENT_SHADER,
  'precision highp float; uniform sampler2D u_shape; void main(){ gl_FragColor = vec4(texture2D(u_shape, vec2(.5)).rgb, 1.); }'));
gl.linkProgram(p); gl.useProgram(p); gl.createTexture();
gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
(function loop() { gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); requestAnimationFrame(loop); })();
"""


class PastedAddressTests(unittest.TestCase):
    def test_address_in_an_error_is_not_a_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            for msg in (
                "Fix: init is not a function\n    <anonymous> file:///E:/work/site/index.html:32",
                "Fix the error at http://localhost:8000/app/page.html:3",
                r"Fix the page E:\work\site\page.html",
            ):
                with self.subTest(msg=msg):
                    self.assertEqual(user_requests_missing_html_path(msg, ws, {"js/a.js"}), [])
            url = "Fix file:///E:/work/site/index.html:32"
            self.assertEqual(html_paths_in_message(url), set())
            self.assertEqual(html_paths_referenced_in_user_message(url), set())
            self.assertEqual(
                user_requests_missing_html_path("Create pages/about.html", ws, set()),
                ["pages/about.html"],
            )


class GateTests(unittest.TestCase):
    def test_own_check_cannot_close_a_blank_page(self) -> None:
        proof = BrowserProof(
            required=True, page_check=PageCheck("index.html", "", [{"assert_canvas_drawn": True}])
        )
        problems = ["never started", "reads texture 1", "reads texture 2", "reads texture 3"]
        trust, seen = TurnTrustReport(), []
        with (
            patch("magent.tools.runtime_assertions._playwright_missing", return_value=None),
            patch.object(BrowserProof, "verdict", return_value="passed"),
            patch(
                "magent.tools.runtime_assertions.run_runtime_assertions",
                side_effect=[{"success": True, "passed": False, "failures": [p]} for p in problems],
            ),
        ):
            for _ in problems:
                step = run_browser_proof_gate(
                    workspace=Path("."), touched_paths={"app.js"}, proof=proof, before={},
                    turn_trust=trust, ui=MagicMock(),
                )
                seen.append(step.action)
        # 2 tries + 1 for the new cause; only another number in the text is not a new cause.
        self.assertEqual(seen, ["retry", "retry", "retry", "proceed"])
        self.assertEqual(trust.browser_proof, NOT_PROVEN)


@unittest.skipIf(_playwright_missing(), "Playwright not installed")
class RealCanvasTests(unittest.TestCase):
    def _report(self, js: str) -> PageCheck | None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(HTML, encoding="utf-8")
            (ws / "app.js").write_text(js, encoding="utf-8")
            return check_page_before_fix(BUG, ws)

    def test_names_the_cause(self) -> None:
        for js, words in (
            (DRAW_2D, ("empty (transparent)", "start() (app.js:2) never ran", "Nothing calls start()")),
            (STILL, ("does not change", "requestAnimationFrame was never called")),
            (WEBGL_EMPTY_TEXTURE, ("flat colour", "u_shape reads a texture without content")),
            ("boot();", ("boot is not defined",)),
        ):
            with self.subTest(words=words):
                check = self._report(js)
                self.assertIsNotNone(check)
                for word in words:
                    self.assertIn(word, check.user_suffix())

    def test_names_the_block_that_never_ran(self) -> None:
        guarded = DRAW_2D + "let ready = null;\nfunction boot() {\n  if (ready) {\n    start();\n  }\n}\nboot();\n"
        report = self._report(guarded).report
        self.assertIn("start() (app.js:2) never ran. It is called at app.js:10", report)
        self.assertIn("inside the block that starts at app.js:9 `if (ready) {`", report)

    def test_moving_canvas_is_fine(self) -> None:
        self.assertIsNone(self._report(DRAW_2D + "start();"))

    def test_js_error_is_reported_next_to_the_blank_canvas(self) -> None:
        self.assertIn("boot is not defined", self._report("boot();").report)

    def test_page_without_canvas_gets_no_canvas_check(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<p>hi</p>", encoding="utf-8")
            self.assertIsNone(check_page_before_fix(BUG, ws))

    def test_gate_compares_with_the_old_files(self) -> None:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as old:
            ws, before = Path(td), Path(old) / "app.js"
            (ws / "index.html").write_text(HTML, encoding="utf-8")
            before.write_text(DRAW_2D, encoding="utf-8")
            (ws / "app.js").write_text(DRAW_2D, encoding="utf-8")
            proof = BrowserProof(required=True, page_check=check_page_before_fix(BUG, ws))
            trust = TurnTrustReport()
            kwargs = {
                "workspace": ws, "touched_paths": {"app.js"}, "proof": proof,
                "before": {"app.js": before}, "turn_trust": trust, "ui": MagicMock(),
            }
            step = run_browser_proof_gate(**kwargs)
            self.assertEqual(step.action, "retry")
            self.assertIn("Nothing calls start()", step.nudge)
            (ws / "app.js").write_text(DRAW_2D + "start();", encoding="utf-8")
            self.assertEqual(run_browser_proof_gate(**kwargs).action, "proceed")
            self.assertEqual(trust.browser_proof, "passed")

    def test_wait_on_many_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            names = [f"s{i}.js" for i in range(30)]
            for n in names:
                (ws / n).write_text("window.n = (window.n || 0) + 1;", encoding="utf-8")
            tags = "".join(f'<script src="{n}"></script>' for n in names)
            (ws / "index.html").write_text(f"<body>{tags}</body>", encoding="utf-8")
            out = run_runtime_assertions(
                ws, "index.html", [{"assert_evaluate": {"expression": "() => window.n === 30"}}]
            )
            self.assertTrue(out["passed"], out)


if __name__ == "__main__":
    unittest.main()
