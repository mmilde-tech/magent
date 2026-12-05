# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

from tools.verification import gate_failure_label


class GateLabelTests(unittest.TestCase):
    def test_missing_file(self) -> None:
        self.assertEqual(gate_failure_label({"kind": "missing_file"}), "MISSING FILE")

    def test_web_bundle(self) -> None:
        self.assertEqual(gate_failure_label({"language": "web"}), "WEB")

    def test_syntax_default(self) -> None:
        self.assertEqual(gate_failure_label({"path": "app.py"}), "SYNTAX")


if __name__ == "__main__":
    unittest.main()