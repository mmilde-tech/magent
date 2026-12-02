# Brief for Cursor: make mAgent reliable at EDITING existing code

Audience: Cursor AI working in this repo (Windows dev box, Python 3.11+, local Qwen Coder on llama-server, ~24k context).
Origin: full static read of the codebase. Nothing below was run live; every claim cites a file/line so you can confirm it before changing anything.

## Implementation status (harness)

Many brief items are already in the tree: syntax transactional revert, gate baseline, stale-read digest refresh, fuzzy edit hints, `replace_block`/`read_block`, fix plan + failure ladder, line budget soft cap (300), strict patches, context read pinning, completion nudge (0.5), pin invalidation on edit (1.7), **JS console baseline + revert (2.3)** (`web_console_probe`, `edit_js_regression`), edit-repair eval harness (6 fixtures). **Next:** `--live --write-baseline` scores. **Recent:** 1.6 outline/symbol auto-peek, apply_patch fuzzy diff, smoke baseline uses JS console snapshot.

## The problem in one paragraph

mAgent is good at greenfield (write_file) and weak at editing existing files. Symptoms: it finds the right bug but cannot land the fix, and it breaks working code while fixing something else. Root cause is NOT the model alone. The harness (a) saves an edit to disk first and checks it afterwards, (b) gives the model little feedback about what an edit actually did, (c) loses the file contents from context between steps, and (d) fights its own safeguards (stale-read guard, line budget). Fix the harness; the same model becomes much better.

## Ground rules for you (Cursor)

1. One change per commit, each with tests. Run `python -m pytest tests/ -q --ignore=tests/golden` and `python -m ruff check .` before every commit.
2. Every new behaviour gets a config flag in `config.py` (env `MAGENT_*`), default ON, so it can be bisected.
3. Do not add more regex "turn modes" or more nudge text. The loop already has ~12 turn flags (`core/turn_mode.py`, `core/intent_signals.py`, 845 lines) and ~10 gates; each nudge eats scarce context. Prefer deterministic code over prompting.
4. Keep Windows behaviour intact (CRLF handling, `_atomic_write_text`, encoding/BOM preservation in `tools/filesystem.py`).
5. Do Phase 0 and Phase 3 first. Without Phase 3 you cannot tell whether anything helped.

---

## PHASE 0 — Stop breaking working code (highest value)

### 0.1 Make edits transactional: validate BEFORE commit, auto-revert on regression
Today: `tool_edit_file` / `tool_apply_patch` / `tool_replace_lines` write to disk (`tools/filesystem.py` ~L559, ~L644, ~L420), then `_attach_syntax_check` (`core/tool_registry.py:578`) runs and only adds `warning: "Edit saved but syntax_check reported errors"`. A file that was valid before and is broken after STAYS broken on disk, and the model must climb out of the hole with more edits (that is the "broke working things" loop).

Do:
- In `core/tool_registry.py` (`execute_tool`, edit/patch/replace_lines/write_file branches): compute `valid_before` via `tool_validate_syntax` on the pre-edit file (cache per path+digest), apply the edit, run the check.
- If `valid_before is True` and `valid_after is False`: restore the pre-edit bytes immediately (BackupStore already has the backup; add `BackupStore.restore_last(rel)` or keep the old text in memory), return `success:false`, `reverted:true`, the syntax errors with line numbers, and a ±6-line excerpt of the attempted region. Do NOT count it as a successful edit in `execution_loop` (`successful_edits`, `touched_paths` at ~L1498).
- If `valid_before is False` (file already broken), allow the edit but only warn if error count/lines went up.
- Flag: `MAGENT_EDIT_REVERT_ON_SYNTAX_REGRESSION=1`.
- Tests: valid JS -> edit that drops a `}` -> file on disk unchanged, result has `reverted:true`.

### 0.2 Baseline-aware gates (do not chase problems that existed before the edit)
No baseline exists anywhere (grep "baseline" in core/tools finds only `turn_integrity.py:320`). Smoke/contrast/coherence gates (`core/turn_gates.py`: `run_web_smoke_gate`, `run_syntax_gate`) judge the end state, so pre-existing failures become the model's "task" and it edits unrelated code to satisfy them.

Do:
- At turn start (in `core/turn_setup.py` / start of `run_turn`), for edit turns on existing projects, snapshot: `evaluate_syntax_gate` result per file the user named + entry HTML, and (if Playwright is available and the project is static web) one `tool_run_web_smoke` result. Store as `turn_baseline`.
- Gates then split failures into `new_since_baseline` (blocking, shown to the model) and `pre_existing` (listed once to the user in the final summary, never nudged to the model).
- Flag: `MAGENT_GATE_BASELINE=1`.

### 0.3 Fix the stale-read guard that blocks the agent's OWN consecutive edits
`ctx.path_read_digests` is written only after `read_file` (`core/execution_loop.py:1375`). After a successful edit the file digest changes but the stored digest does not, so the very next `edit_file/apply_patch` on that path is rejected by `read_stale_block_reason` (`core/read_before_edit.py`) with "changed on disk after your read_file". The model then burns a step and ~12k chars re-reading the whole file. On a 24k context this is a main reason multi-part fixes stall.

Do: after every successful write tool, refresh `ctx.path_read_digests[path]` to the new digest AND adjust `ctx.read_line_windows[path]` (clear it, or shift it). Better: make the edit result contain the new region (see 1.1) so a re-read is unnecessary. Add a test in `tests/test_read_stale_guard.py`: edit A then edit B on the same file without a re-read must succeed.

### 0.4 Rework the edit line budget (it creates half-applied fixes)
`MAGENT_MAX_EDIT_LINES_PER_FILE_PER_TURN=120` (`config.py:409`, `core/edit_line_budget.py`). `_line_delta` counts added+removed, so changing one line costs 2 and the real allowance is ~60 changed lines per file. A legitimate multi-part fix on a 400-line script trips it mid-way, leaving the file half-modified, and the error tells the model to "continue in a follow-up message". That is exactly "broke it while fixing it".

Do: count changed lines (max(added, removed) per hunk, not the sum), raise the default (e.g. 300), and make it a soft warning first (one nudge at 70%) before blocking. Never block a step that completes a started multi-edit unit: add a per-turn "fix plan" (see 2.1) and budget per plan item, or simply warn instead of block when the previous edit on this path was <3 steps ago.

### 0.5 The "minimal-change task: reply done" nudge ends fixes after one edit
`core/execution_loop.py` ~L1534–1548: after the FIRST successful edit on minimal/layout/ui-feature turns it queues "Reply done in chat and do not call more tools". If the fix needed two places (e.g. HTML id + JS handler), the turn ends half-fixed. Change it: only suggest finishing after `validate_syntax` passed AND the model's own stated checklist (2.1) is complete. Remove the unconditional wording.

---

## PHASE 1 — Make the fix actually land

### 1.1 Return the edited region in every successful edit result
`tool_edit_file` returns only `{path, replacements, encoding, match_mode}` (`tools/filesystem.py:571`). The model never sees what the file now looks like or the new line numbers, so the next edit is based on memory.

Do: for `edit_file`, `apply_patch`, `replace_lines` add `after_excerpt` = the changed span ±5 lines, with line numbers (`"123: ..."`), capped ~1.5k chars, plus `new_total_lines`. Also add `line_shift` (net lines added) so later line-number-based edits can be corrected.

### 1.2 Better failure feedback when `old_string` is not found
`_edit_context_hint` (`tools/filesystem.py:82`) shows 8 lines around the first substring hit of the first line only. For drifted code that is usually empty/wrong.

Do: use `difflib.SequenceMatcher`/`get_close_matches` over a sliding window of `len(old_lines)` file lines to return the top-1 closest block WITH line numbers and a unified diff of "what you sent" vs "what is on disk". Also: if exactly one block scores >0.9, apply it automatically (`match_mode: "fuzzy_auto"`) and report it. Keep a hard guard: never auto-apply on Python/YAML unless indentation is identical.

### 1.3 Relaxed matching corrupts indentation
In `_apply_relaxed_replace` (`tools/filesystem.py:139–157`) the single-line branch re-applies the file's indent, but the multi-line branch inserts `new_lines` verbatim: when whitespace drifted enough to need relaxed matching, the replacement keeps the model's (wrong) indentation, producing misindented JS/Python/CSS. Also line-stripped matching ignores indentation entirely, which is wrong for Python.

Do: compute the indent delta between the matched file block's first line and `old_lines[0]` and apply it to every `new_lines` line; disable relaxed mode for `.py/.yaml/.yml/.pyi` unless indentation deltas are consistent.

### 1.4 `apply_patch` can edit the wrong thing
`tools/patch_apply.py`, `_find_hunk_start`: the `remove-anchor-minimal` mode deletes the `-` lines wherever they are found even when the context lines did not match, and fuzzy blank skipping goes up to 5 blank lines. `core/edit_string_normalize.py:patch_lines_equivalent` treats `background` and `background-color` as equal, so a `-` line can delete a different property. Local models emit many bad hunks; the engine should be strict.

Do: (a) require that, for any mode other than `exact`, the number of context lines that matched is >= 2 (or the block is a pure insertion with a unique anchor); (b) remove the CSS shorthand equivalence from `-` lines (keep it, if at all, only for context lines); (c) return the matched line range and mode in the result so the model/user can see where it landed; (d) keep the 6-hunk cap.

### 1.5 A block-level edit tool (largest single quality win for small models)
Models fail at reproducing exact strings and line numbers. They are much better at "rewrite this whole function/rule/element". Add:

- `replace_block(path, selector, new_content)` where `selector` is a symbol: JS/TS function or class method name (use `tools/outline.py` ideas; for JS use `node --check`-validated brace matching or esprima via Node if available), Python def/class (use `ast` line spans — free and exact), CSS selector (rule span, reuse `css_duplicate_rules` / `_rule_line_span` in `tools/verification.py`), HTML element by `id` (use `html.parser` positions).
- The tool resolves the span itself, swaps it, and goes through the same transactional path as 0.1. The model only supplies the new text of the whole block.
- Register it in `core/tool_registry.py` (schema + dispatch), add to `WRITE_BUDGET_TOOLS`, `EDIT_TOUCH_TOOLS`, read-before-edit lists in `core/execution_loop.py` (~L1205, L1224, L1292), and mention it first in the web-repair and extend-existing prompts/skills.
- Add `read_block(path, selector)` so the model can read exactly one function with line numbers (cheap in context, avoids reading 12k-char slices).

### 1.6 Auto-peek shows the wrong part of the file
On a read-before-edit block the loop attaches lines 1–45 of the file (`core/execution_loop.py` ~L1244–1259). The bug is almost never in the first 45 lines. Do: if the blocked call has an `old_string`/patch/`start_line`, peek around its best fuzzy match (reuse 1.2); else use `outline_file`.

### 1.7 Keep the file the model is editing IN context
`core/context_manager.py:_shrink_stale_payloads` (L269) keeps only the last 2 tool results at full size; everything older is cut to `CONTEXT_STALE_TOOL_MAX_CHARS=1800`. `paths_read_this_turn` stays "satisfied", so the model is allowed to edit from a truncated memory of the file. Combined with `TOOL_READ_FILE_MAX_CHARS=12000` that is the "detects the issue, can't write the fix" gap.

Do:
- Treat `read_file`/`read_block` results for paths touched this turn as pinned: keep the most recent read per path at full size (up to a per-file cap), drop older reads of the same path first.
- When a pinned read is shrunk anyway, remove that path from `paths_read_this_turn` so the next edit forces a fresh (small, targeted) read.
- Tool-result stubs should say "re-read lines X–Y", not just truncate.

---

## PHASE 2 — Diagnose -> plan -> fix one issue at a time

Today diagnosis and repair happen as free text plus gate nudges. Make it structured, in code:

### 2.1 Issue ledger + fix plan
- Add `core/fix_plan.py`: for edit/fix turns the model first calls a tiny `report_issues` tool (list of `{id, file, symbol_or_lines, problem, fix}`), mAgent stores it in the turn state (not in `.local-agent/plan.md`, which currently needs ACT mode and often loops — see `update_plan` handling in `execution_loop.py` ~L1356).
- mAgent then walks the ledger: "Fix issue 1/3 only." After each edit -> auto `validate_syntax` (already attached) -> auto-mark done when the edit result has `syntax_check.valid==true`, next issue. The model cannot declare done while ledger items are open; it cannot start issue 2 before 1 is applied or explicitly marked "cannot fix, reason".
- This replaces most of the per-situation nudge text in `execution_loop.py` (~L1510–1600) and `core/edit_turn_guidance.py`.

### 2.2 Failure ladder for a failed edit (deterministic, not "try again")
Attempt 1: `edit_file` (with 1.2 feedback) -> attempt 2: `replace_block` or `replace_lines` using the excerpt -> attempt 3: ask for `write_file` of the single block into a scratch string and let mAgent splice it. After 3 failures on the same issue: stop, report the issue to the user with the exact failing snippet, move on. Never loop the same tool call (the identical-call guard at `execution_loop.py:164–166` already exists; build on it).

### 2.3 Behavioural verification, not only syntax
`validate_syntax` (node --check / ast) proves "parses", not "works". `verify_runtime` exists but the model must author the steps. Add an automatic cheap check for web turns: load the page in the existing Playwright harness (`tools/builtin_web_smoke.py`), collect console errors, uncaught exceptions, failed requests, and compare with the baseline from 0.2. New runtime errors after an edit => treated like a syntax regression (revert candidate, see 0.1).

### 2.4 Temperature / sampling for edit turns
`config.LLM_TEMPERATURE=0.3`, profile override 0.25 (`core/model_profiles.py`). For tool-calling edit steps use 0.1–0.15 (and keep higher only for greenfield writing). Make it per-turn-mode in `core/turn_setup.py`.

---

## PHASE 3 — Measure it (do this early)

There is no eval that measures editing quality. `evals/` only has 20 intent fixtures; `scripts/agent_e2e_run.py` is a single "add two cards" scenario. You cannot tell if a change helped.

Build `evals/edit_repair/`:
- 15–25 small fixture projects (static HTML/CSS/JS, plus 3–4 Python files) each with ONE injected bug of a known class: missing closing brace/tag, wrong selector, wrong id between HTML and JS, off-by-one, listener rebound in a render loop, duplicated CSS rule, wrong import path, wrong variable name, etc.
- Per fixture: `task.txt` (the user prompt), `check.py` (deterministic pass/fail: parse OK + a Playwright/pytest assertion that the bug is gone), and `must_still_pass.py` (assertions on UNRELATED behaviour that worked before — this is the "did not break anything" metric).
- Runner `scripts/run_edit_evals.py`: copies fixture to a temp dir, runs a headless turn (reuse `scripts/agent_e2e_run.py` / `tests/harness/capture_ui.py`), records: fixed?, regressed?, steps used, tool-error count, reverted-edit count, gate retries. Output a table + JSON for diffing between commits. Run each fixture 3x (the repo's own target is "stable 2/3 runs", `docs/EVALS.md`).
- Also add FakeLLM-driven unit tests (`tests/harness/fake_llm.py`) for the plumbing: transactional revert, baseline split, fix-ledger flow, stale-guard refresh.
- Success bar: fix-rate >= 70% and regression-rate <= 5% on the corpus with the default local model; record the baseline numbers BEFORE Phase 0 so improvement is provable.

---

## PHASE 4 — Reduce harness noise (after the above)

- System prompt (`core/conversation.py`) has ~45 rule bullets plus web rules, skills, memory, profile. On a 24k window that is a large fixed tax. Cut to ~12 short rules; move web specifics into skills loaded on demand. Remove rules that duplicate hard enforcement already in code (read-before-edit, extension rules, placeholder guard).
- Too many turn modes (`minimal`, `layout`, `ui_feature`, `contrast`, `web_repair`, `scoped`, `file_scope`, `smoke_fixup`…): each toggles different iteration caps (`config.py:302–319`) and nudges. Collapse into two: `EDIT` and `EXPLORE`, with caps derived from the fix ledger size instead of regex guesses on the prompt.
- Gate stack order is serial and each retry re-nudges (`execution_loop.py:1738–1910`). With baseline (0.2) most of these become advisory summaries to the user rather than model-facing retries.
- Context: consider `MAGENT_POWER_PROFILE`-style larger ctx as default if the hardware allows (24576 vs 32768, `config.py:34`); edit quality correlates strongly with how much of the file fits.

---

## Suggested order of work

1. Phase 3 skeleton + record baseline numbers.
2. 0.3 (stale guard) — smallest change, immediate relief.
3. 0.1 (transactional edits) and 1.1 (after_excerpt).
4. 0.4, 0.5.
5. 1.2, 1.3, 1.4, 1.6, 1.7.
6. 1.5 (`replace_block` / `read_block`).
7. 0.2 (baseline gates), 2.3.
8. 2.1/2.2 (ledger + ladder), 2.4.
9. Phase 4 cleanup, guided by eval numbers.

## Known limits of this review

- Static reading only; the test suite and a live model run were not executed in this pass (this review ran on a Mac without the dev environment).
- Items were prioritised by mechanism, not measured frequency. Use `turn-trace.jsonl` and `step-events.jsonl` (see `docs/STABILIZATION.md`) from a few real failing sessions to confirm which of 0.3, 0.4, 1.7 hurts most before investing in the larger items.
