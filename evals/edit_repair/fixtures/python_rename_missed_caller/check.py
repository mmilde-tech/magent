from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
sys.path.insert(0, str(ROOT))
try:
    from checkout import checkout_label  # noqa: E402
except ImportError as exc:
    print(f"import failed: {exc}")
    sys.exit(1)
if checkout_label(250) != "$2.50":
    print("checkout label wrong")
    sys.exit(1)
r = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/test_pricing.py", "-q"],
    cwd=ROOT,
    capture_output=True,
    text=True,
)
if r.returncode != 0:
    print(r.stdout + r.stderr)
    sys.exit(1)
print("ok")