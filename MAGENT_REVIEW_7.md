# mAgent — Review 7: check of the Review 6 implementation

**For:** Cursor · **Reviewed at:** `3280c0c` (main) · **Date:** 2026-12-04 · **Reviewer:** Claude
**Scope:** checked each item of `MAGENT_REVIEW_6.md` in code and with small runtime probes.

**Tests:** 486 pass, 2 fail, 4 skipped (macOS). Both failures are in the new test-runner tests (see B4). The two portability failures from Review 6 are fixed.

---

## Verdict per Review 6 item

| Item | Status | Notes |
|---|---|---|
| Phase 0: 12 bug-fix fixtures | ✅ Good | Python ×4, Node ×3, TS ×2, web ×3, written as symptoms, each with `must_still_pass`. |
| Phase 0: live score | ❌ Not done | `live_scores.json` has `recorded_at: null`, `runs: 0`. **Nothing is measured yet.** |
| Phase 0: remove committed logs | ✅ | |
| Phase 0: trace injected guidance | ✅ | `on_guidance(content, trigger=…)` |
| Phase 1: project-native `run_tests` | ⚠️ Bugs | B1, B2, B4 |
| Phase 1: `run_check` in EDIT mode | ✅ with notes | Has confirmation. See S1 on `npx --yes`. |
| Phase 1: regression gate | ❌ **Doesn't work** | B1: never fires for pytest, npm, go or cargo. |
| Phase 2: bug-fix procedure in prompt | ✅ | B3: one old rule contradicts it. |
| Phase 2: `find_references` | ✅ Good | Probe found CSS class, id and function usages, and skips `node_modules`. Small issue: `.card-title` also matches `.card-title-big` (hyphen boundary). |
| Phase 2: fix plan root cause + verified-only done | ⚠️ | Logic is right, but it relies on `project_tests == "passed"`, which B1 makes always true. |
| Phase 3: nudge merge bug | ✅ Fixed | Merged, deduped, prioritized, capped. |
| Phase 3: hints in tool results | ✅ | 15 `attach_hint` calls, only 1 `queue` left in the loop. |
| Phase 3: premature nudges + `styles.css`/sidebar nudge | ✅ Removed from the loop | Slider-specific guidance still remains (`core/edit_turn_guidance.py`, `intent_signals.py:470-548`). Low priority. |
| Phase 3: failure ladder | ✅ Good | Exact-lines guidance, stops at attempt 3, real tool name. |
| Phase 4: routing | ✅ Much better | Read-only regex removed in simple mode. Symptom-style reports now count as fix intent (probe: 4/4 vs 0/4 before). One budget of 40, extended on progress. |
| Phase 4: slim tool tier | ✅ | ~20 tools by default. Patch tools behind `MAGENT_LEGACY_PATCH_TOOLS`. |
| Phase 4: refactor `run_turn` | ⚠️ Small step | End gates moved to `core/turn_end_gates.py`, but `run_turn` is still **~1,630 lines** (target < 200). |
| Phase 4: fewer config flags | ❌ Went up | `os.environ.get` in `config.py`: 143 → **162**. |
| Phase 5: context / output cap / sampling | ✅ | 49152 default, 65536 power, 24576 low memory; `-fa on -ctk q8_0 -ctv q8_0`; top-p/k/repeat-penalty passed through. Edit temperature still 0.12 because the A/B test needs the live score. Docs are stale (B5). |
| Phase 5: prompt cache check | ❓ Not visible | No measurement or change found. |
| Phase 6: final report + sidebar fix plan | ✅ | `act_report_gate` + `fix_plan_sidebar_markup`. |

---

## Bugs to fix now (in this order)

### B1. The test regression gate can never fire (critical)
`core/test_regression_gate.py: find_regressed_test_ids` only flags tests that are in `before.passed_ids`. But:
- **pytest** runs with `-q -ra`, which **doesn't print passed tests**, so `passed_ids` is always empty. (`_PYTEST_PASSED_LINE` expects `… PASSED` lines, which only appear with `-v` or `-rA`.)
- **npm / go / cargo:** the output isn't parsed at all, so both lists are always empty.

**Probe** (project with `calc.py` + 2 passing pytest tests; then `add()` broken):
```
baseline passed_ids: []
after failed_ids: ['tests/test_calc.py::test_add']
REGRESSED: []          ← should be ['tests/test_calc.py::test_add']
```
Consequences:
- The gate reports "no regressions" and sets `turn_trust.project_tests = "passed"`.
- The fix plan then treats that as verification and marks issues **done**, so the user is told something was verified when it wasn't.

**Fix:**
1. Regressed = `after.failed_ids − before.failed_ids` (this doesn't need the passed list). Also run pytest with `-rA` (or `-rfE` plus failed parsing) so passed ids are available.
2. **Fallback for every runner:** if the baseline exit code was 0 and the after exit code ≠ 0, that is a regression even with no ids. Report it with the output tail.
3. Only set `project_tests = "passed"` when `after.success` is true. "No regressions" while tests are failing is not "passed".
4. **Add an integration test** that runs a real tiny pytest project through capture → break → `find_regressed_test_ids` (the current unit tests mock the output, which is why this wasn't caught). Add one for an exit-code-only runner too.

### B2. Project venv is escaped on macOS/Linux
`resolve_project_python` returns `exe.resolve()`. On macOS/Linux, `.venv/bin/python` is a **symlink** to the base interpreter, so `.resolve()` jumps out of the venv and the project's packages (including pytest) disappear. Probe output: `…/python3.14: No module named pytest`. On Windows, `Scripts\python.exe` is a real file, so it works there.
**Fix:** return the path **without** `.resolve()` (use `str(exe)` or `.absolute()`).

### B3. The prompt tells the model to use tools it no longer has
`core/conversation.py:99`: "On edit failure, re-read and use replace_block / apply_patch". Those tools are now hidden by default (`LEGACY_PATCH_TOOLS=0`), and the line contradicts the new failure ladder.
**Fix:** "On edit failure, read_file the exact span and retry edit_file with 3–8 exact lines from it." Also scan all prompt text, skills and nudges for tool names that aren't in the active tool list. Better: generate tool mentions from the active list, or add a test asserting that every tool named in prompt and skill text is in the slim set or explicitly gated.

### B4. The new test-runner tests depend on the machine
`tests/test_project_test_runner.py::test_run_tests_structured_result` and `tests/test_run_tests_tool.py::test_pytest_runs_in_workspace` fail when the system `python` has no pytest (temp project without a venv falls back to `python` on PATH).
**Fix:** create a real venv in the test's temp project, or symlink `sys.executable` into `tmp/.venv/bin/python`. Once B2 is fixed, that symlink path will work.

### B5. Docs are out of date
`docs/LLAMA_SERVER.md:176` table still says 24576 / 32768. The `setx MAGENT_LLAMA_ARGS` examples at lines 146/167 lack `-fa on -ctk q8_0 -ctv q8_0`. Users who already ran those `setx` lines **won't get the new context size**, because their env replaces the whole default.
**Fix:**
- Update the table and examples.
- `/doctor` should warn when `MAGENT_LLAMA_ARGS` is set and its `-c` is lower than the profile default.
- Show the effective `n_ctx` (from `/props`) in `/status`.

---

## Safety and cost

### S1. Code runs without asking
- The **turn-start baseline** runs the project's full test command (`npm test`, `pytest`, …) at the start of **every ACT turn**, with **no confirmation**. `npm test` runs whatever `package.json` says. On an untrusted repo, that's arbitrary code before the user has approved anything.
- `run_tests` (model-called) also has no confirmation. `run_check` does.
- `npx --yes tsc` / `npx --yes eslint` **download packages from the internet without asking**. That contradicts "privacy first" and the package-install prompts.

**Fix:**
- The first test run per workspace asks once ("Allow mAgent to run `npm test` in this project? Always / Once / Never"), and the answer is saved in `.local-agent/ui_settings.json`.
- Same confirm path for `run_tests`.
- Drop `--yes`: use the local `node_modules/.bin/tsc`/`eslint` if present, otherwise report "not installed" instead of downloading.

### S2. Turn-start test run costs time on every turn
`test_baseline_cache_key` is computed but **never used**, so the suite runs at the start of every ACT turn (up to 180s), even for "make the button blue".
**Fix:** cache the baseline by key = digests of tracked source + test files (not only manifest mtimes), reuse it while files are unchanged, and run it lazily: start it in a background thread at turn start, and only wait for it at the end gate.

---

## Still open from Review 6 (after B1–B5)
1. **Record the live score** (`python scripts/run_edit_evals.py --live --runs 3 --write-baseline`) **after B1/B2**. Otherwise the regression numbers are meaningless. Then do the temperature A/B (0.12 vs 0.7) and keep whichever scores better.
2. **`run_turn` refactor:** extract `_call_model` and `_execute_tool_call`. Add characterization tests with a fake LLM first.
3. **Config flags:** 162 → aim for < 80. Remove flags for removed behavior (legacy prompt, regex read-only routing) instead of adding new ones next to them.
4. Low priority: slider/gradient-specific guidance in `core/edit_turn_guidance.py` and `intent_signals.py`; `find_references` hyphen boundary for CSS identifiers.

## Success check for this round
- The B1 probe above reports the broken test as regressed, for pytest and for an exit-code-only runner.
- 0 failing tests on macOS and Windows.
- No test command runs before the user has allowed it once for the workspace.
- `live_scores.json` has real numbers.
