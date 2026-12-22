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
from src.cart import item_count, remove_last_item  # noqa: E402

c: dict[str, int] = {}
remove_last_item(c)
try:
    item_count(c)
except KeyError as exc:
    print(f"empty cart crashed: {exc}")
    sys.exit(1)
print("ok")