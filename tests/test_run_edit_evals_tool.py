# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from pathlib import Path

from magent.config import PermissionMode
from magent.core.edit_evals_autocheck import (
    harness_paths_touched,
    user_edit_eval_direct_request,
    user_edit_eval_intent,
)
from magent.tools.run_edit_evals import find_edit_eval_repo, tool_run_edit_evals

ROOT = Path(__file__).resolve().parents[1]


def test_find_edit_eval_repo_from_repo_root():
    assert find_edit_eval_repo(ROOT) == ROOT.resolve()


def test_tool_plumbing_in_repo():
    r = tool_run_edit_evals(ROOT, mode="plumbing", permission=PermissionMode.EDIT)
    assert r["success"] is True
    out = r.get("output") or ""
    assert "python_off_by_one_loop" in out
    assert "web_shared_css_class" in out


def test_harness_touched_prefixes():
    assert harness_paths_touched({"magent/core/execution_loop.py"}, ROOT)
    assert harness_paths_touched({"magent/tools/patch_apply.py"}, ROOT)
    assert not harness_paths_touched({"core/execution_loop.py"}, ROOT)
    assert not harness_paths_touched({"README.md"}, ROOT)


def test_plain_language_intent():
    assert user_edit_eval_intent("please run edit repair evals")
    assert user_edit_eval_direct_request("run plumbing evals")
    assert not user_edit_eval_intent("verify my changes to the nav")
    assert not user_edit_eval_direct_request("fix app.js and run edit repair evals after")


def test_workspace_plumbing_any_folder(tmp_path: Path):
    (tmp_path / "app.js").write_text("function ok(){}\n", encoding="utf-8")
    r = tool_run_edit_evals(
        tmp_path,
        mode="workspace",
        permission=PermissionMode.EDIT,
        touched_paths=["app.js"],
    )
    assert r["success"] is True
    assert "Checked syntax" in (r.get("output") or "")