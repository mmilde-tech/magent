# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
from __future__ import annotations

import unittest

from tools.js_delegation_audit import delegation_data_attr_warnings


class JsDelegationAuditTests(unittest.TestCase):
    def test_flags_target_data_index(self) -> None:
        js = """
        container.addEventListener('input', onRowInput);
        function onRowInput(event) {
          const target = event.target;
          const raw = target.getAttribute('data-index');
        }
        """
        warns = delegation_data_attr_warnings(js)
        self.assertEqual(len(warns), 1)
        self.assertIn("closest", warns[0])

    def test_skips_without_delegation(self) -> None:
        js = "button.addEventListener('click', () => {});"
        self.assertEqual(delegation_data_attr_warnings(js), [])

    def test_ok_with_closest_only(self) -> None:
        js = """
        container.addEventListener('input', onRowInput);
        function onRowInput(event) {
          const row = event.target.closest('.item');
          const raw = row && row.getAttribute('data-index');
        }
        """
        self.assertEqual(delegation_data_attr_warnings(js), [])


if __name__ == "__main__":
    unittest.main()