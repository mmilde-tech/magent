# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.tools.web_smoke_styles import audit_page_contrast, contrast_ratio


def _audit_html(html: str) -> list[str]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise unittest.SkipTest("playwright not installed")
    from magent.tools.web_smoke_styles import CONTRAST_AUDIT_JS  # noqa: F401 — smoke bundle

    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "index.html"
        path.write_text(html, encoding="utf-8")
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(headless=True)
            except Exception as exc:
                raise unittest.SkipTest(f"chromium unavailable: {exc}") from exc
            page = browser.new_page()
            page.goto(path.as_uri())
            result = audit_page_contrast(page, theme="light")
            browser.close()
    return result.failures, result.skipped


class ContrastMathTests(unittest.TestCase):
    def test_white_on_dark_blue_passes(self) -> None:
        ratio = contrast_ratio("rgb(255, 255, 255)", "rgb(24, 40, 72)")
        self.assertIsNotNone(ratio)
        assert ratio is not None
        self.assertGreaterEqual(ratio, 3.0)

    def test_white_on_near_white_fails(self) -> None:
        ratio = contrast_ratio("rgb(255, 255, 255)", "rgba(255, 255, 255, 0.95)")
        self.assertIsNotNone(ratio)
        assert ratio is not None
        self.assertLess(ratio, 1.1)


class ContrastAuditPolicyTests(unittest.TestCase):
    def test_gradient_ancestor_no_false_h1_fail(self) -> None:
        html = """<!DOCTYPE html>
<html><head><style>
body { margin: 0; color: #111; background: radial-gradient(circle, #eee, #888); }
.panel { background: rgba(255,255,255,0.96); padding: 8px; }
.banner { background: linear-gradient(90deg, rgb(70, 100, 200), #0a0a0a); color: #fff; }
</style></head><body><div class="panel"><div class="banner"><h1>App</h1></div></div></body></html>"""
        failures, skipped = _audit_html(html)
        h1 = [x for x in failures if "(h1)" in x or " h1" in x]
        self.assertEqual(h1, [], failures)

    def test_solid_low_contrast_still_fails(self) -> None:
        html = """<!DOCTYPE html><html><head><style>
body { background: #fafafa; color: #111; }
h1 { color: #e0e0e0; background: #ffffff; display: inline-block; }
</style></head><body><h1>Low contrast title</h1></body></html>"""
        failures, _skipped = _audit_html(html)
        self.assertTrue(any("h1" in line.lower() for line in failures), failures)

    def test_image_background_skips_h1(self) -> None:
        html = """<!DOCTYPE html><html><head><style>
.hero { background-image: url('data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7');
  background-size: cover; padding: 40px; color: #fff; }
</style></head><body><div class="hero"><h1>On photo</h1></div></body></html>"""
        failures, skipped = _audit_html(html)
        self.assertFalse(any("h1" in line.lower() for line in failures), failures)
        self.assertTrue(any(s.get("selector") == "h1" for s in skipped), skipped)


if __name__ == "__main__":
    unittest.main()