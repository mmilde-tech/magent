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

if last_n_bars([5], 1) != [5]:
    print("single-value chart slice broken")
    sys.exit(1)
print("ok")