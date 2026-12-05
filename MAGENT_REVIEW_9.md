# mAgent — Review 9: check of the Review 8 fixes

**For:** Cursor · **Reviewed at:** `3af64eb` (main) · **Date:** 2026-12-05 · **Reviewer:** Claude
**Tests:** 492 pass, 0 fail, 4 skipped (macOS, run with `MAGENT_STATE_DIR` pointed at a temp folder).

## Verdict per Review 8 item

| Item | Status | Evidence |
|---|---|---|
| N1: stale bytecode | ✅ Fixed (by `-B`) | Probe: `+`→`-` same-size edit right after a run is caught 3/3 with `-B`. The new integration test passes. **But** `--import-mode=importlib` was also added and breaks real projects. See P2. |
| N2: tsc test | ✅ Fixed | Fake `node_modules/.bin/tsc` shim. The "None when not installed" test is still missing (small). |
| N3.1: consent outside the workspace | ✅ Fixed | Stored in `STATE_DIR/project_test_consent.json`, keyed by the resolved workspace path. A workspace `ui_settings.json` is ignored. |
| N3.2: re-ask when what the command runs changes | ❌ Not done | Still keyed by command text. `npm test` stays "always" after `package.json` `scripts.test` changes. |
| N3.4: "once" → "this session" label | ❌ Not done | Prompt still says "(y) once". |
| N4: cheap baseline | ⚠️ Partly, with bugs | A disk cache was added. It doesn't survive a restart (P1) and can blame the agent for the user's change (P3). There's no background thread and no skip-when-no-edits. |
| Live score | ❌ Not done | `live_scores.json` still `recorded_at: null`. |
| `run_turn` / flags | ❌ | Flags 162 → **163** (new `MAGENT_TEST_REGRESSION_BASELINE_CACHE`). |

---

## New findings

### P1. The baseline cache is never reused after a restart (and files pile up)
`core/test_baseline_cache.py: _workspace_slug` uses Python's built-in `hash()`. That value is **randomized in every new process** (PYTHONHASHSEED), so each mAgent start gets a different file name.
Probe: two separate runs on the same unchanged project → `fresh`, `fresh`. Two calls in the same process → `fresh`, `cached`. After 3 runs on one project there were 3 cache files.
**Fix:** `hashlib.sha256(str(workspace.resolve()).encode()).hexdigest()[:16]`. Keep only the newest file per workspace (overwrite or prune older ones).

### P2. `--import-mode=importlib` breaks a common test layout (remove it)
In importlib mode, pytest doesn't put the test folder on `sys.path`. A test file that imports a helper next to it (`tests/helpers.py` + `from helpers import x`, a very common pattern) fails to collect.
Probe: default `pytest` → `3 passed`. mAgent's flags → `ERROR tests/test_h.py … Interrupted: 1 error during collection`.
Effect: the model sees errors the user never had. It may then "fix" the test setup, which is exactly the kind of collateral breakage we're trying to stop. And `-B` alone already fixes N1 (verified).
**Fix:** drop `--import-mode=importlib` and keep `-B`. Add a test fixture with `tests/helpers.py` that must pass through `run_detected_tests`.

### P3. A cached baseline can blame the agent for the user's own change
The cache key only hashes the **first 160** `.py/.js/.ts…` files in alphabetical order. Changes in any later file, or in other file types (`.json` fixtures, `.html`, `.css`, `.toml` data, snapshot files), don't invalidate it.
Probe: project with 170 small modules in `aaa/` plus `zzz/ops.py`.
1. Turn 1 captures a baseline (all pass).
2. The user breaks `zzz/ops.py` by hand.
3. Turn 2 reuses the cached "all pass" baseline.
4. The end gate reports `['tests/test_sub.py::test_sub', '__exit_code_regression__']`, so **the agent is told it broke a test it never touched** and is pushed to "fix" it.

**Fix (pick one):**
- **Preferred:** in a git repo, key on `git rev-parse HEAD` + `git status --porcelain` + the content hash of each dirty file. That is fast, complete, and has no file limit. Outside git, hash **all** non-ignored files (any type), with no count limit; skip ignored folders *while walking* (`os.walk`, pruning `dirnames`), not after `rglob`.
- Also: when the end gate finds regressions, check each regressed test against the files the agent touched. If the agent touched nothing the test imports and the cache was used, re-run the baseline instead of blocking.

Side note: `rglob("*")` walks all of `node_modules` / `.venv` before filtering. That was 0.66 s for 30k files in a probe; real `node_modules` folders are often 5–10× bigger, and it runs at turn start and again in the end gate. Pruning while walking fixes it.

### P4. A failed fix silently becomes the new "normal"
`run_test_regression_gate` saves the **after** result as the next baseline, even when regressions remain after max retries. On the next turn those broken tests count as "already failing", so the agent is never asked about them again.
**Fix:** only save the after-result as the new baseline when `regressed` is empty. Otherwise keep the old baseline, so the user sees the regression again next turn until it's fixed or they accept it.

### P5. Consent test writes into the real state folder
`tests/test_project_test_consent.py` writes to the real `STATE_DIR/project_test_consent.json` (with backup/restore). A crash mid-test would leave the user's real consent file changed. Patch `_CONSENT_FILE` to a temp path instead. Same for any baseline-cache test.

---

## Still open
1. N3.2: hash of what the test command runs (`scripts.test` text, or interpreter path) in the consent entry; ask again if it changes. Label "once" as "this session".
2. N4 rest: start the baseline in a background thread and only wait for it in the end gate. Skip it on turns with no edits.
3. **Live score**, then the temperature A/B (0.12 vs 0.7). On the Windows PC with llama-server running: `python scripts/run_edit_evals.py --live --runs 3 --write-baseline`.
4. `run_turn` split and config flags (163 → < 80).

## Next steps, in order
1. P2 (one-line removal + test) and P1 (one line).
2. P3 (git-based cache key) and P4 (don't save a failed state).
3. P5, N3.2 and the label.
4. Live score.
5. Background baseline, then the `run_turn` split and flag cut.
