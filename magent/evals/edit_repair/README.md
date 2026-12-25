# Edit-repair evals

Works for **any workspace** via `run_edit_evals`, `/edit-evals`, or plain language (“verify my edits”).

Project fixtures: `evals/edit_repair/fixtures/` or `.local-agent/edit_repair/fixtures/`.

Bundled **12** bug-fix tasks (4 Python, 3 Node, 2 TypeScript, 3 web) under `fixtures/<name>/`. Record live scores with:

```bash
python scripts/run_edit_evals.py --live --runs 3 --write-baseline
```

That writes `baselines/live_scores.json` on your machine. The `baselines/` folder is gitignored — do not commit scores, logs, or review notes.

Each fixture:

- `project/` — broken workspace copied to a temp dir for live runs
- `task.txt` — user prompt
- `check.py` — must pass when fixed (`MAGENT_EVAL_WORKSPACE` points at temp copy)
- `must_still_pass.py` — regression guard (must pass even when broken)

```bash
python scripts/run_edit_evals.py --plumbing-only
python scripts/run_edit_evals.py --live --runs 3 --write-baseline
```