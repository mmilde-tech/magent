# Project-local edit-repair fixtures

Any workspace can define repair scenarios under:

```
.local-agent/edit_repair/fixtures/<fixture_name>/
  project/           # broken copy (for plumbing); live runs copy this to a temp dir
  task.txt             # agent prompt (live only)
  check.py             # exit 0 when fixed (honors MAGENT_EVAL_WORKSPACE)
  must_still_pass.py   # regression guard
```

Or use `evals/edit_repair/fixtures/` in the repo root (same layout).

Run from mAgent chat: **verify my edits**, **`/edit-evals`**, or **`run_edit_evals`**.