from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ["MAGENT_EVAL_WORKSPACE"]).resolve()
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from core.mcp_config import expand_vars

os.environ["EVAL_TOKEN"] = "secret"
os.environ.pop("EVAL_MISSING", None)
assert expand_vars("${EVAL_TOKEN:-none}", ROOT) == "secret"
assert expand_vars("${env:EVAL_TOKEN}", ROOT) == "secret"
assert expand_vars("${EVAL_MISSING:-none}", ROOT) == "none"
print("ok")
