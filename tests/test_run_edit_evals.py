# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from magent.evals.edit_repair.runner import list_fixtures, run_plumbing, summarize_live
from magent.evals.edit_repair.runner import LiveResult

ROOT = Path(__file__).resolve().parents[1]


def test_edit_repair_fixtures_listed():
    names = {p.name for p in list_fixtures()}
    expected = {
        "python_off_by_one_loop",
        "python_keyerror_empty_cart",
        "python_mutable_default_arg",
        "python_rename_missed_caller",
        "node_missing_await",
        "node_wrong_this_binding",
        "node_util_breaks_caller",
        "ts_interface_field_rename",
        "ts_missing_null_check",
        "web_shared_css_class",
        "web_event_delegation",
        "web_form_submit_reload",
    }
    assert expected <= names
    assert len(names) == 12


def test_plumbing_all_fixtures():
    for fix in list_fixtures():
        row = run_plumbing(fix)
        assert row.must_still_pass_on_broken, fix.name
        assert row.check_passes_on_broken_fixture, fix.name


def test_summarize_live_rates():
    rows = [
        LiveResult("a", fixed=True, regressed=False, skipped=False),
        LiveResult("b", fixed=False, regressed=True, skipped=False),
    ]
    s = summarize_live(rows)
    assert s["fix_rate"] == 0.5
    assert s["regression_rate"] == 0.5


def test_run_edit_evals_plumbing_cli():
    p = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "run_edit_evals.py"), "--plumbing-only"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert p.returncode == 0, p.stderr + p.stdout