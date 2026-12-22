from __future__ import annotations

import unittest

from magent.core.context_pins import invalidate_pin_for_path


class ContextPinTests(unittest.TestCase):
    def test_invalidate_drops_preserve_id(self) -> None:
        pins: dict[str, str] = {"app.js": "tc-1"}
        preserve = {"tc-1", "tc-2"}
        invalidate_pin_for_path(pins, preserve, path="app.js")
        self.assertEqual(pins, {})
        self.assertEqual(preserve, {"tc-2"})


if __name__ == "__main__":
    unittest.main()