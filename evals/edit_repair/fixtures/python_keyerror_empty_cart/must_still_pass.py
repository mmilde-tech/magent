from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
sys.path.insert(0, str(ROOT))
from src.cart import remove_last_item  # noqa: E402

c = {"a": 1, "b": 2}
remove_last_item(c)
if c != {"a": 1}:
    print("remove_last_item regressed")
    sys.exit(1)
print("ok")