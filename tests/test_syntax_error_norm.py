from __future__ import annotations

import unittest

from magent.core.syntax_error_norm import normalize_syntax_error_message


class SyntaxErrorNormTests(unittest.TestCase):
    def test_strips_line_numbers(self) -> None:
        a = normalize_syntax_error_message("Line 4: Unexpected token")
        b = normalize_syntax_error_message("Line 6: Unexpected token")
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()