# Live edit-repair evals (Phase 3 measure)

```powershell
cd C:\path\to\magent
.\.venv\Scripts\python.exe scripts\run_edit_evals.py --plumbing-only
.\.venv\Scripts\python.exe scripts\run_edit_evals.py --live --runs 3 --write-baseline
```

Requires **llama-server / LM Studio** reachable (`core.lmstudio.is_reachable()`).

## Progress lines (stderr)

While `--live` runs, lines like:

```text
[edit-eval] live: 6 fixture(s) × 3 run(s) = 18 agent turns
[edit-eval] fixture 2/6: js_render_rebind
[edit-eval] 2/6 js_render_rebind run 1/3 — bootstrapping session…
[edit-eval] 2/6 js_render_rebind run 1/3 — agent turn (local model)…
[edit-eval] 2/6 js_render_rebind run 1/3 — fixed=True regress=False iters=12 …
```

Stdout/stderr may also show Rich **edit diffs** from the eval UI — that is normal.

## Outputs

Written under `magent/evals/edit_repair/baselines/` (gitignored — local only, not part of the repo):

| File | Meaning |
|------|---------|
| `latest.json` | Live scores (`fix_rate`, `regression_rate`, per run) |
| `plumbing.json` | Harness-only (`--plumbing-only`) |
| `live_scores.json` | Machine-readable live summary |

**Target:** fix_rate ≥ **0.70**, regression_rate ≤ **0.05** (`docs/EVALS.md`).

## Tail a log file

```powershell
.\.venv\Scripts\python.exe scripts\run_edit_evals.py --live --runs 3 --write-baseline 2>&1 |
  Tee-Object evals\edit_repair\baselines\live_run_log.txt
Get-Content evals\edit_repair\baselines\live_run_log.txt -Wait -Tail 30
```

Progress `[edit-eval]` lines are on **stderr** — they appear in the tee file when using `2>&1`.