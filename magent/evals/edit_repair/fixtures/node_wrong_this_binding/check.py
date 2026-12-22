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
runner = r"""
const { Counter } = require('./counter');
const c = new Counter();
c.inc(); c.inc();
const v = c.handlers()[0]();
if (v !== 2) { console.error('handler saw', v); process.exit(1); }
console.log('ok');
"""
r = subprocess.run(["node", "-e", runner], cwd=ROOT, capture_output=True, text=True)
if r.returncode != 0:
    print(r.stdout + r.stderr)
    sys.exit(1)
print("ok")