from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
src = (ROOT / "tags.py").read_text(encoding="utf-8")
tree = ast.parse(src)
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name == "add_tag":
        defaults = node.args.defaults
        if defaults and isinstance(defaults[-1], ast.List):
            print("mutable list default still present")
            sys.exit(1)
sys.path.insert(0, str(ROOT))
from tags import add_tag  # noqa: E402

a = add_tag("a")
b = add_tag("b")
if b != ["b"]:
    print(f"second call should be fresh list, got {b}")
    sys.exit(1)
print("ok")