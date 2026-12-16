from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ["MAGENT_EVAL_WORKSPACE"]).resolve()
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from tools.filesystem import tool_find_files

with tempfile.TemporaryDirectory() as td:
    ws = Path(td)
    (ws / "tools").mkdir()
    (ws / "tools" / "a.py").write_text("", encoding="utf-8")
    (ws / "b.py").write_text("", encoding="utf-8")
    paths = lambda q: sorted(m["path"] for m in tool_find_files(ws, q)["matches"])
    assert paths("tools/*.py") == ["tools/a.py"], paths("tools/*.py")
    assert paths("*.py") == ["b.py", "tools/a.py"]
    assert paths("b.py") == ["b.py"]
print("ok")
