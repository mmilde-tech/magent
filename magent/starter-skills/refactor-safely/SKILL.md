---
name: refactor-safely
description: Restructure existing code (rename, extract, split, move) without changing behaviour — find every caller, keep tests green.
triggers: refactor, clean up the code, cleanup the code, restructure, extract a function, extract function, split the file, split this file, rename the function, rename the class, rename the variable, rename the method, move the function, remove duplicate code, deduplicate
needs: code
version: 1.0.0
---

# refactor-safely

Behaviour must be the same before and after. A refactor that also "fixes" things is two changes — do the
refactor only, and list other problems you noticed at the end.

1. **Baseline:** run the project's tests (`run_check` `project_tests`) or the entry point before editing and
   note the result. If nothing can run, say so and keep the change small.
2. **Find every use** before renaming or moving: `find_references` and `search_in_files` for the name
   (also in strings, templates, configs, docs, HTML `id`/`class`, imports, `__all__`, exports).
3. Change in small steps; after each step the code must still import/run. Moving code: create the new
   place, switch callers, then delete the old one.
4. Public names (exported API, CLI flags, config keys, URLs) keep an alias or need the user's OK.
5. **After:** same tests again — same pass count. `git_diff` to review: no unrelated edits, no formatting churn
   in lines you did not need to touch.
