# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.edit_result_enrich import enrich_edit_result


class EditResultEnrichTests(unittest.TestCase):
    def test_meaningful_change_no_false_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            path = "app.js"
            f = ws / path
            f.write_text("const a = 1;\n", encoding="utf-8")
            before = f.read_text(encoding="utf-8")
            f.write_text("const a = 2;\n", encoding="utf-8")
            out = enrich_edit_result(
                ws,
                path,
                {"success": True},
                before_text=before,
            )
            self.assertNotIn("no_progress", out)
            self.assertNotIn("meaningful", (out.get("warning") or "").lower())
            self.assertIn("after_excerpt", out)


if __name__ == "__main__":
    unittest.main()