# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# Run curated regression suites (see evals/registry.py).
#
# Usage:
#   python scripts/run_evals.py              # default p0 suite
#   python scripts/run_evals.py --suite gates
#   python scripts/run_evals.py --suite full -q

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.registry import DEFAULT_SUITE, SUITES


def main() -> int:
    parser = argparse.ArgumentParser(description="Run mAgent eval regression suites")
    parser.add_argument(
        "--suite",
        choices=sorted(SUITES.keys()),
        default=DEFAULT_SUITE,
        help=f"Eval suite name (default: {DEFAULT_SUITE})",
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="Pass -q to pytest")
    parser.add_argument(
        "--list",
        action="store_true",
        help="List suites and exit",
    )
    args = parser.parse_args()
    if args.list:
        for name, paths in sorted(SUITES.items()):
            print(f"{name} ({len(paths)} modules)")
            for p in paths:
                print(f"  {p}")
        return 0
    paths = SUITES[args.suite]
    if not paths:
        print(f"Suite {args.suite!r} is empty.", file=sys.stderr)
        return 2
    cmd = [sys.executable, "-m", "pytest", *paths]
    if args.quiet:
        cmd.append("-q")
    print(f"Eval suite={args.suite!r} ({len(paths)} modules)")
    result = subprocess.run(cmd, cwd=ROOT)
    return int(result.returncode)


if __name__ == "__main__":
    raise SystemExit(main())