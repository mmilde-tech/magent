# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import unittest

from magent.config import PermissionMode
from magent.core.resume_safety import FULL_RESUME_NOTICE, full_resume_notice


class ResumeSafetyTests(unittest.TestCase):
    def test_full_only_when_resumed(self) -> None:
        self.assertIsNone(full_resume_notice(resumed=False, permission=PermissionMode.FULL))
        self.assertIsNone(full_resume_notice(resumed=True, permission=PermissionMode.EDIT))
        self.assertEqual(
            full_resume_notice(resumed=True, permission=PermissionMode.FULL),
            FULL_RESUME_NOTICE,
        )


if __name__ == "__main__":
    unittest.main()