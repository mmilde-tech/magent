# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from magent.config import PermissionMode
from magent.core.startup import bootstrap
from magent.memory.session_memory import SessionRecord


class StartupReadonlyResumeTests(unittest.TestCase):
    def test_read_only_wins_over_resumed_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            rec = SessionRecord.new(ws, "test-model", PermissionMode.FULL)
            rec.save()
            args = Namespace(
                workspace=ws,
                model=None,
                read_only=True,
                resume=rec.id,
                no_analyze=True,
                analyze=False,
            )
            with patch("magent.core.startup.lmstudio.is_reachable", return_value=True):
                with patch("magent.core.startup.lmstudio.pick_model_id", return_value="test-model"):
                    session, *_rest, err = bootstrap(args)
            self.assertIsNone(err)
            assert session is not None
            self.assertEqual(session.permission, PermissionMode.READ_ONLY)


if __name__ == "__main__":
  unittest.main()