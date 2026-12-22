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
from chart import last_n_bars  # noqa: E402

got = last_n_bars([10, 20, 30, 40], 3)
if got != [20, 30, 40]:
    print(f"expected [20, 30, 40], got {got}")
    sys.exit(1)
print("ok")