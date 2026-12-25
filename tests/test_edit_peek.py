from __future__ import annotations

import unittest

from magent.core.edit_peek import _selector_line_window, resolve_peek_window


class EditPeekTests(unittest.TestCase):
    def test_function_selector_window(self) -> None:
        text = "function alpha() {\n  return 1;\n}\n"
        w = _selector_line_window(text, "alpha", "app.js")
        self.assertIsNotNone(w)
        assert w is not None
        self.assertEqual(w[0], 1)

    def test_resolve_replace_block_selector(self) -> None:
        text = "function beta() {}\nfunction gamma() {}\n"
        w = resolve_peek_window(
            "replace_block",
            text,
            {"selector": "gamma"},
            path="app.js",
        )
        self.assertIsNotNone(w)
        assert w is not None
        self.assertGreaterEqual(w[0], 1)


if __name__ == "__main__":
    unittest.main()