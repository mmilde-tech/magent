# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.tools.runtime_verify_bootstrap import (
    build_suite_from_discovery,
    discover_web_behaviors,
    ensure_runtime_verify_yaml,
    WebBehaviorDiscovery,
)


_SAMPLE_HTML = """<!DOCTYPE html>
<html><body>
<div id="app">
  <div id="gradientPreview"></div>
  <button id="generateBtn">Go</button>
  <input type="range" id="angle" min="0" max="360" value="90">
  <div id="colorStopsContainer">
    <input type="range" class="stop-slider" id="stop1" min="0" max="100" value="50">
    <input type="range" class="opacity-slider" id="stopOpacity1" min="0" max="100" value="100">
  </div>
</div>
<script src="app.js"></script>
</body></html>
"""


class RuntimeVerifyBootstrapTests(unittest.TestCase):
    def test_discover_gradient_tool(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(_SAMPLE_HTML, encoding="utf-8")
            (ws / "app.js").write_text(
                "const p = document.getElementById('gradientPreview');\n", encoding="utf-8"
            )
            disc = discover_web_behaviors(ws)
            self.assertIsNotNone(disc)
            assert disc is not None
            self.assertEqual(disc.preview, "#gradientPreview")
            self.assertEqual(disc.generate_btn, "#generateBtn")
            self.assertIn("#angle", disc.range_sliders)
            self.assertTrue(disc.has_tests())

    def test_build_suite_has_slider_steps(self) -> None:
        disc = WebBehaviorDiscovery(
            preview="#gradientPreview",
            generate_btn="#generateBtn",
            range_sliders=["#angle"],
        )
        suite = build_suite_from_discovery(disc)
        blob = str(suite)
        self.assertIn("assert_style_changed", blob)
        self.assertIn("#angle", blob)
        self.assertIn("gradientPreview", blob)

    def test_container_sliders_tested_alongside_angle(self) -> None:
        disc = WebBehaviorDiscovery(
            preview="#gradientPreview",
            range_sliders=["#angle"],
            stops_container="#colorStopsContainer",
            container_range_selectors=[
                "#colorStopsContainer .stop-slider",
                "#colorStopsContainer .opacity-slider",
            ],
        )
        suite = build_suite_from_discovery(disc)
        blob = str(suite)
        self.assertIn("stop-slider", blob)
        self.assertIn("opacity-slider", blob)
        self.assertIn("wait_for", blob)
        self.assertGreaterEqual(
            blob.count("assert_style_changed"),
            3,
        )

    def test_ensure_writes_managed_yaml_on_repair_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(_SAMPLE_HTML, encoding="utf-8")
            (ws / "app.js").write_text("x=1\n", encoding="utf-8")
            msg = "the gradient generator is broken — sliders do not update the preview"
            out = ensure_runtime_verify_yaml(
                ws, user_text=msg, touched_paths={"scripts.js"}
            )
            self.assertEqual(out.get("action"), "created")
            path = ws / ".local-agent" / "runtime-verify.yaml"
            self.assertTrue(path.is_file())
            text = path.read_text(encoding="utf-8")
            self.assertIn("magent_managed: true", text)
            self.assertIn("gradientPreview", text)

    def test_generic_dashboard_page_gets_suite(self) -> None:
        html = """<!DOCTYPE html>
<html><body>
<div id="app">
  <header><nav><a id="navHome" href="#home">Home</a></nav></header>
  <main class="dashboard">
    <section id="dashboardStats"></section>
    <button type="button" id="refreshStats">Refresh</button>
  </main>
</div>
<script src="app.js"></script>
</body></html>"""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(html, encoding="utf-8")
            (ws / "app.js").write_text("console.log('ok')\n", encoding="utf-8")
            disc = discover_web_behaviors(ws)
            self.assertIsNotNone(disc)
            assert disc is not None
            self.assertEqual(disc.suite_kind, "generic")
            self.assertTrue(disc.has_tests())
            self.assertIn("#refreshStats", disc.safe_clicks)
            suite = build_suite_from_discovery(disc)
            blob = str(suite)
            self.assertIn("assert_no_js_errors", blob)
            self.assertIn("assert_evaluate", blob)
            self.assertIn("generic", suite["name"])
            out = ensure_runtime_verify_yaml(
                ws,
                user_text="build dashboard layout",
                touched_paths={"index.html"},
            )
            self.assertEqual(out.get("action"), "created")
            self.assertGreaterEqual(int(out.get("steps") or 0), 3)

    def test_dashboard_container_does_not_emit_dot_dashboard(self) -> None:
        html = """<!DOCTYPE html><html><body>
<div class="dashboard-container"><header>ATOP</header></div>
</body></html>"""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(html, encoding="utf-8")
            disc = discover_web_behaviors(ws)
            self.assertIsNotNone(disc)
            assert disc is not None
            self.assertNotIn(".dashboard", disc.visibility_checks)
            self.assertIn("header", disc.visibility_checks)

    def test_user_owned_yaml_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(_SAMPLE_HTML, encoding="utf-8")
            la = ws / ".local-agent"
            la.mkdir()
            (la / "runtime-verify.yaml").write_text(
                "magent_managed: false\nsuites: []\n", encoding="utf-8"
            )
            out = ensure_runtime_verify_yaml(
                ws,
                user_text="fix broken gradient",
                touched_paths={"app.js"},
                force=True,
            )
            self.assertEqual(out.get("reason"), "user_owned")


    def test_canvas_preview_is_checked_for_pixels_not_a_background(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(
                '<div id="app"><canvas id="preview"></canvas>'
                '<input type="range" id="speed"></div>',
                encoding="utf-8",
            )
            suite = build_suite_from_discovery(discover_web_behaviors(ws))
            text = str(suite["steps"])
            self.assertIn("{'assert_canvas_drawn': '#preview'}", text)
            self.assertNotIn("backgroundImage", text)


if __name__ == "__main__":
    unittest.main()