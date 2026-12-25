# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from magent.core.edit_no_progress import is_no_progress_edit, semantic_normalized
from magent.tools.verification import tool_validate_syntax
from pathlib import Path


def test_semantic_ignores_line_comment():
    before = "x = 1; // old\n"
    after = "x = 1; // new comment\n"
    assert is_no_progress_edit(before, after, "foo.js")


def test_semantic_detects_logic_change():
    before = "return index;\n"
    after = "return item.closest('.x');\n"
    assert not is_no_progress_edit(before, after, "foo.js")


def test_js_validate_node_before_heuristic_paren(tmp_path: Path):
    """Gradient-style JS must not fail delimiter balance when node --check passes."""
    js = tmp_path / "app.js"
    js.write_text(
        "const x = `linear-gradient(${a}deg, rgba(0,0,0,0.5) 50%)`;\n"
        "(function(){ return (1); })();\n",
        encoding="utf-8",
    )
    r = tool_validate_syntax(tmp_path, "app.js")
    assert r.get("valid") is True, r