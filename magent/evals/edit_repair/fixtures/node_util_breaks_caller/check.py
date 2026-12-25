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
const { invoiceTotal } = require('./invoice');
const { label } = require('./shipping');
if (invoiceTotal([10, 5]) !== 15) {
  console.error('invoice', invoiceTotal([10, 5]));
  process.exit(1);
}
if (label(['Ship:', ' USA']) !== 'Ship: USA') {
  console.error('label', label(['Ship:', ' USA']));
  process.exit(1);
}
console.log('ok');
"""
r = subprocess.run(["node", "-e", runner], cwd=ROOT, capture_output=True, text=True)
if r.returncode != 0:
    print(r.stdout + r.stderr)
    sys.exit(1)
print("ok")