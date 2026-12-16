from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ["MAGENT_EVAL_WORKSPACE"]).resolve()
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from core.edit_line_budget import estimate_tool_line_change

with tempfile.TemporaryDirectory() as td:
    ws = Path(td)
    (ws / "a.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
    grow = {"path": "a.py", "start_line": 1, "end_line": 1, "content": "x = 1\n" + "z = 0\n" * 400}
    cut = {"path": "a.py", "start_line": 1, "end_line": 1, "content": ""}
    assert estimate_tool_line_change(ws, "replace_lines", grow).delta == 0
    assert estimate_tool_line_change(ws, "replace_lines", cut).delta == 1
print("ok")
