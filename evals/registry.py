# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Curated pytest paths for predictability / regression (P1 eval skeleton)."""

from __future__ import annotations

# Suites grow toward ~20 prompt+fixture cases; today they group existing tests.
SUITES: dict[str, list[str]] = {
    "p0": [
        "tests/test_context_manager.py",
        "tests/test_write_file_guard.py",
        "tests/test_git_commit.py",
        "tests/test_turn_repair.py",
    ],
    "gates": [
        "tests/test_turn_gates_web_smoke.py",
        "tests/test_verify_loop_guard.py",
        "tests/test_contrast_edit_intent.py",
        "tests/test_smoke_scope.py",
    ],
    "patch": [
        "tests/test_patch_apply.py",
        "tests/test_fake_llm_delivery_loop.py",
    ],
    "intent": [
        "tests/test_intent_fixtures.py",
        "tests/test_turn_mode.py",
        "tests/test_contrast_edit_intent.py",
    ],
    "tools": [
        "tests/test_search_regex.py",
        "tests/test_replace_lines.py",
        "tests/test_run_tests_tool.py",
        "tests/test_read_stale_guard.py",
    ],
    "edit_repair": [
        "tests/test_run_edit_evals.py",
        "tests/test_edit_syntax_revert.py",
        "tests/test_block_tools.py",
        "tests/test_patch_apply.py",
        "tests/test_fix_plan.py",
    ],
    "full": [],  # filled below
}

SUITES["full"] = list(
    dict.fromkeys(path for paths in SUITES.values() for path in paths if path)
)

DEFAULT_SUITE = "p0"