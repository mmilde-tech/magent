# Mid-size project tasks

Eight tasks on a real project of about 400 source files: mAgent's own code at a pinned commit
(`BASE_COMMIT` in `materialize.py`), so scores stay comparable while mAgent changes. Bugs are
described only by symptom, as a user would.

```powershell
python scripts/run_edit_evals.py --mid --plumbing-only          # no model: broken fails, solution passes
python scripts/run_edit_evals.py --mid --live --write-baseline  # needs the model server
python scripts/run_edit_evals.py --mid --live --fixture bug_glob_with_folder
python -m evals.repo_map.run                                    # no model: does repo_map find the right file?
```

A live turn on a 4 GB card can take many minutes; add `--resume` to continue a stopped run.

A task folder holds `task.txt` (what the model is told), `check.py` (did it work) and `base.json`:
`broken` plants the bug, `solution` proves the task can be solved. `must_still_pass.py` is shared.
