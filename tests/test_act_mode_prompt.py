# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
from pathlib import Path

from config import PermissionMode
from core.conversation import BUG_FIX_PROCEDURE, build_system_prompt_for_turn


def test_act_turn_includes_bug_fix_procedure():
    with tempfile.TemporaryDirectory() as td:
        prompt = build_system_prompt_for_turn(
            Path(td), PermissionMode.EDIT, planning=False, asking=False
        )
        assert "find_references" in prompt
        assert "run_tests" in prompt
        assert BUG_FIX_PROCEDURE.splitlines()[0] in prompt


def test_ask_turn_excludes_act_addon():
    with tempfile.TemporaryDirectory() as td:
        prompt = build_system_prompt_for_turn(
            Path(td), PermissionMode.EDIT, asking=True
        )
        assert "Bug-fix method" not in prompt