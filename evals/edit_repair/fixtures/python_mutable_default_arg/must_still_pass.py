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
from tags import add_tag  # noqa: E402

first = add_tag("only")
if first != ["only"]:
    print("basic append broken")
    sys.exit(1)
print("ok")