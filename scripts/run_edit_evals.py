# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Run edit-repair eval fixtures (plumbing or live agent turns)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from magent.evals.edit_repair.discover import resolve_edit_eval_scope
from magent.evals.edit_repair.runner import (
    clear_live_checkpoint,
    list_fixtures,
    live_result_from_dict,
    load_live_checkpoint,
    recorded_eval_model,
    resolve_eval_model,
    run_live_fixture,
    run_plumbing,
    save_live_checkpoint,
    summarize_live,
    write_baseline,
    write_live_scores,
    write_performance_review_md,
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
        help="Fixture folder name, or comma-separated names",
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
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Continue a paused live run from evals/edit_repair/baselines/live_run_checkpoint.json",
    )
    parser.add_argument(
        "--mid",
        action="store_true",
        help="Use the mid-size project tasks (evals/edit_repair/mid) instead of the small fixtures",
    )
    args = parser.parse_args()

    ws = Path(args.workspace).resolve() if args.workspace else ROOT
    scope = resolve_edit_eval_scope(
        ws,
        include_bundled=not args.no_bundled,
    )
    if args.mid:
        from magent.evals.edit_repair.mid.materialize import MID_ROOT, base_available
        from magent.evals.edit_repair.runner import use_mid_baselines

        if not base_available():
            print("The pinned commit is missing: run git fetch --unshallow", file=sys.stderr)
            return 1
        use_mid_baselines()
    names = list_fixtures([MID_ROOT] if args.mid else scope.fixture_roots)
    if args.fixture:
        wanted = {n.strip() for n in args.fixture.split(",") if n.strip()}
        names = [p for p in names if p.name in wanted]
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
        bad = [
            r
            for r in rows
            if not r.must_still_pass_on_broken or (args.mid and not r.check_passes_on_broken_fixture)
        ]
        if args.mid:
            for r in bad:
                print(f"{r.fixture}: {r.check_output}\n{r.guard_output}", file=sys.stderr)
        return 0 if not bad else 1

    if not args.live:
        print("Tip: use --plumbing-only or --live", file=sys.stderr)
        return 0

    total = len(names)
    runs_n = max(1, args.runs)
    live_rows: list = []
    if not args.resume:
        clear_live_checkpoint()
    checkpoint = load_live_checkpoint() if args.resume else None
    if args.resume:
        if not checkpoint:
            print("No live_run_checkpoint.json — run without --resume first.", file=sys.stderr)
            return 1
        if int(checkpoint.get("runs_per_fixture", 0)) != runs_n:
            print(
                f"Checkpoint runs_per_fixture={checkpoint.get('runs_per_fixture')} "
                f"does not match --runs {runs_n}.",
                file=sys.stderr,
            )
            return 1
        if checkpoint.get("model") != args.model:
            print("Warning: --model differs from checkpoint model.", file=sys.stderr)
        raw = checkpoint.get("results") or []
        live_rows = [live_result_from_dict(r) for r in raw if isinstance(r, dict)]
        print(
            f"[edit-eval] resume: {len(live_rows)} run(s) already recorded",
            file=sys.stderr,
            flush=True,
        )

    eval_model = resolve_eval_model(args.model)

    def _persist_artifacts(*, complete: bool = False) -> None:
        summary_now = summarize_live(live_rows)
        model_label = eval_model
        if model_label in ("", "unknown"):
            for r in live_rows:
                if getattr(r, "model", ""):
                    model_label = r.model
                    break
        save_live_checkpoint(
            results=live_rows,
            runs_per_fixture=runs_n,
            model=model_label,
        )
        if args.write_baseline:
            write_live_scores(
                live_rows,
                summary_now,
                model=model_label,
                runs_per_fixture=runs_n,
            )
            write_performance_review_md(
                live_rows,
                summary_now,
                model=model_label,
                runs_per_fixture=runs_n,
                complete=complete,
            )

    remaining = total * runs_n - len(live_rows)
    print(
        f"[edit-eval] live: {total} fixture(s) × {runs_n} run(s); "
        f"{remaining} turn(s) remaining",
        file=sys.stderr,
        flush=True,
    )
    for fix_i, fix in enumerate(names, 1):
        done = sum(1 for r in live_rows if r.fixture == fix.name and not r.skipped)
        if done >= runs_n:
            continue
        print(
            f"[edit-eval] fixture {fix_i}/{total}: {fix.name} "
            f"({done}/{runs_n} runs done)",
            file=sys.stderr,
            flush=True,
        )

        def _on_run(_row) -> None:
            live_rows.append(_row)
            _persist_artifacts(complete=False)

        run_live_fixture(
            fix,
            model=args.model,
            runs=runs_n,
            skip_runs=done,
            progress_label=f"{fix_i}/{total}",
            on_run_complete=_on_run,
        )
    summary = summarize_live(live_rows)
    if len(live_rows) >= total * runs_n:
        clear_live_checkpoint()
    final_model = recorded_eval_model(eval_model, live_rows)
    if args.write_baseline:
        path = write_baseline(live_rows, summary)
        scores = write_live_scores(
            live_rows,
            summary,
            model=final_model,
            runs_per_fixture=runs_n,
        )
        review = write_performance_review_md(
            live_rows,
            summary,
            model=final_model,
            runs_per_fixture=runs_n,
            complete=len(live_rows) >= total * runs_n,
        )
        print(f"Baseline written: {path}", file=sys.stderr)
        print(f"Live scores written: {scores}", file=sys.stderr)
        print(f"Review markdown: {review}", file=sys.stderr)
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