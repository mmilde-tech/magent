# Edit-repair evals

Works for **any workspace** via `run_edit_evals`, `/edit-evals`, or plain language (“verify my edits”).

Project fixtures: `evals/edit_repair/fixtures/` or `.local-agent/edit_repair/fixtures/`.

Bundled examples under `fixtures/<name>/`:

- `project/` — broken workspace copied to a temp dir for live runs
- `task.txt` — user prompt
- `check.py` — must pass when fixed (`MAGENT_EVAL_WORKSPACE` points at temp copy)
- `must_still_pass.py` — regression guard (must pass even when broken)

```bash
python scripts/run_edit_evals.py --plumbing-only
python scripts/run_edit_evals.py --live --runs 3 --write-baseline
```