# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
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

from magent.evals.registry import DEFAULT_SUITE, SUITES


def intent_fixture_report() -> tuple[int, int]:
    from magent.evals.intent_eval import load_intent_fixtures, run_intent_fixture

    fixtures = load_intent_fixtures()
    passed = sum(1 for fx in fixtures if not run_intent_fixture(fx))
    return passed, len(fixtures)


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
    parser.add_argument(
        "--intent-report",
        action="store_true",
        help="Print intent JSON fixture pass rate (evals/fixtures/intent)",
    )
    args = parser.parse_args()
    if args.intent_report:
        passed, total = intent_fixture_report()
        pct = (100.0 * passed / total) if total else 0.0
        print(f"Intent fixtures: {passed}/{total} passed ({pct:.0f}%)")
        return 0 if passed == total else 1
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