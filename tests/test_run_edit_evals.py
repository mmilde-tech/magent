# Copyright (c) 2026 M.Milde

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from evals.edit_repair.runner import list_fixtures, run_plumbing, summarize_live
from evals.edit_repair.runner import LiveResult

ROOT = Path(__file__).resolve().parents[1]


def test_edit_repair_fixtures_listed():
    names = [p.name for p in list_fixtures()]
    assert "missing_brace_js" in names
    assert "wrong_id_html_js" in names
    assert "unclosed_html_tag" in names
    assert "js_delegate_data_index" in names
    assert "css_wrong_rule_target" in names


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