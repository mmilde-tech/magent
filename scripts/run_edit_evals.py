# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Run edit-repair eval fixtures (plumbing or live agent turns)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.edit_repair.discover import resolve_edit_eval_scope
from evals.edit_repair.runner import (
    list_fixtures,
    run_live_fixture,
    run_plumbing,
    summarize_live,
    write_baseline,
    write_live_scores,
    write_plumbing_baseline,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Edit-repair eval runner")
    parser.add_argument(
        "--plumbing-only",
        action="store_true",
        help="Validate fixture scripts on broken baseline (no agent)",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run headless agent turn per fixture (needs local model server)",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=1,
        help="Repeat live runs per fixture (default 1; use 3 for stability)",
    )
    parser.add_argument("--model", default=None, help="Model id override")
    parser.add_argument(
        "--fixture",
        default=None,
        help="Run one fixture folder name only",
    )
    parser.add_argument(
        "--workspace",
        default=None,
        help="User project workspace (for resolving project-local fixtures)",
    )
    parser.add_argument(
        "--no-bundled",
        action="store_true",
        help="Do not include bundled mAgent eval fixtures",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    parser.add_argument(
        "--write-baseline",
        action="store_true",
        help="Save live results to evals/edit_repair/baselines/latest.json",
    )
    parser.add_argument(
        "--write-plumbing-baseline",
        action="store_true",
        help="Save --plumbing-only snapshot to evals/edit_repair/baselines/plumbing.json",
    )
    args = parser.parse_args()

    ws = Path(args.workspace).resolve() if args.workspace else ROOT
    scope = resolve_edit_eval_scope(
        ws,
        include_bundled=not args.no_bundled,
    )
    names = list_fixtures(scope.fixture_roots)
    if args.fixture:
        names = [p for p in names if p.name == args.fixture]
    if not names:
        print(
            "No fixtures under evals/edit_repair/fixtures or .local-agent/edit_repair/fixtures",
            file=sys.stderr,
        )
        return 1

    if args.plumbing_only:
        rows = [run_plumbing(p) for p in names]
        if args.json:
            print(json.dumps([r.__dict__ for r in rows], indent=2))
        else:
            for row in rows:
                print(
                    f"{row.fixture}: broken_ok={row.check_passes_on_broken_fixture} "
                    f"guard={row.must_still_pass_on_broken}"
                )
        if args.write_plumbing_baseline:
            path = write_plumbing_baseline(rows)
            print(f"Plumbing baseline written: {path}", file=sys.stderr)
        bad = [r for r in rows if not r.must_still_pass_on_broken]
        return 0 if not bad else 1

    if not args.live:
        print("Tip: use --plumbing-only or --live", file=sys.stderr)
        return 0

    live_rows = []
    total = len(names)
    runs_n = max(1, args.runs)
    print(
        f"[edit-eval] live: {total} fixture(s) × {runs_n} run(s) = {total * runs_n} agent turns",
        file=sys.stderr,
        flush=True,
    )
    for fix_i, fix in enumerate(names, 1):
        print(
            f"[edit-eval] fixture {fix_i}/{total}: {fix.name}",
            file=sys.stderr,
            flush=True,
        )
        live_rows.extend(
            run_live_fixture(
                fix,
                model=args.model,
                runs=runs_n,
                progress_label=f"{fix_i}/{total}",
            )
        )
    summary = summarize_live(live_rows)
    if args.write_baseline:
        path = write_baseline(live_rows, summary)
        scores = write_live_scores(
            live_rows,
            summary,
            model=args.model,
            runs_per_fixture=runs_n,
        )
        print(f"Baseline written: {path}", file=sys.stderr)
        print(f"Live scores written: {scores}", file=sys.stderr)
    if args.json:
        print(json.dumps({"summary": summary, "results": [r.__dict__ for r in live_rows]}, indent=2))
    else:
        print(f"Summary: {summary}")
        for row in live_rows:
            if row.skipped:
                print(f"  {row.fixture}: SKIPPED ({row.skip_reason})")
            else:
                print(
                    f"  {row.fixture}: fixed={row.fixed} regress={row.regressed} "
                    f"iters={row.iterations} reverted={row.reverted_edits} err={row.edit_tool_errors}"
                )
    if summary.get("fix_rate") is not None and summary["fix_rate"] < 0.7:
        print("WARN: fix_rate below 70% target", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())