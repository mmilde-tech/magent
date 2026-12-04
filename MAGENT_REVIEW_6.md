# mAgent — Review 6: why bug-fixing still breaks things, and the plan

**For:** Cursor (implementing agent) · **Reviewed at:** `5d8e0cd` (main) · **Date:** 2026-12-04
**Reviewer:** Claude (static review + probes + test run on macOS)

> Read the whole brief before starting. Work in the phase order given. **Phase 0 comes first**: without a live score, you can't tell whether any later change helps or hurts.

---

## 0. Status check of the previous plan (`docs/HARNESS_RELIABILITY_PLAN.md`)

Verified in code:

| Item | Status |
|---|---|
| #1 fuzzy auto-apply default off | ✅ `config.py:286` default `"0"` |
| #2 block_resolve spans | ✅ first pass landed (tests added) |
| #3 false no_progress warning | ✅ |
| #4 baseline ignores line numbers | ✅ landed (`core/syntax_error_norm.py`), but the plan doc still lists it as open. Update the doc. |
| #5 eval leaks into user workspaces | ✅ |
| #6 fix plan marks done too early | ⚠️ Partly done. `resolve_open_issues_on_turn_success` still treats "file touched + syntax passed" as fixed, and it also marks issues with **no file** as done (`core/fix_plan.py`, `if not norm_file or …`). That is the same "it parses, so it's fixed" assumption. |
| #8 MCP lazy connect | ✅ |
| #9 tool schema compact | ✅ |
| #10 fixtures | ⚠️ 8 fixtures, **all web (HTML/CSS/JS)**. No Python, TS, Node or multi-file regression fixtures. **There is still no live score.** `evals/edit_repair/baselines/live_run_*.txt` were committed as UTF-16 logs, though the plan says not to commit them. |

Tests: **465 pass, 2 fail, 4 skipped** (macOS). Both failures are about portability, not logic:
- `tests/test_image_ref_paths.py::test_resolve_imports_copy_into_workspace`: macOS `/private/var` symlink. Compare `resolve()`d paths.
- `tests/test_tool_schema_compact.py::test_sanitize_eval_output_strips_abs_paths`: Windows paths on POSIX give `<path>` where the test expects `<workspace>`. Make `sanitize_eval_output` handle Windows-style paths on every OS, or mark the test Windows-only.
- Also: `SyntaxWarning: "\p" invalid escape` at `interface/terminal_ui.py:427`. Use a raw string.

---

## 1. Diagnosis: why mAgent creates well but breaks things when fixing

Creating a file is easy for the harness to judge: the file exists, it parses, and the page loads. Fixing a bug needs three things the harness doesn't give the model today:

1. **A way to see the bug and confirm it's gone** (reproduce, then re-run).
2. **A method**: find the root cause and check what else depends on the code before changing it.
3. **Enough calm context** to hold the relevant code in view without the harness talking over it.

mAgent's gates check **"does it still parse / does the page load"**. They never check **"is the bug fixed, and does everything that worked before still work"**. Every finding below follows from that gap.

### R1. No reproduce → fix → re-verify loop (highest impact)
- `run_terminal` needs FULL permission, so by default the agent can't run the code it is fixing.
- `tools/run_tests.py` supports **Python only** and runs with **mAgent's own interpreter** (`sys.executable`, line ~55), not the project's venv. On a real user project, that usually ends in ImportError. It doesn't support `npm test`, vitest/jest, `tsc --noEmit`, `go test` or `cargo test`.
- The end-of-turn gates (syntax, typecheck, smoke, runtime-verify, verify.yaml, read-before-edit, delivery, work-claim, target-file) never re-run the project's own tests. A behavioral regression in a file that still parses passes every gate.
- `runtime-verify` only runs on regex-detected "web repair turns", using auto-generated YAML.

### R2. The prompt teaches tool mechanics, not debugging
`core/conversation.py: COMPACT_CORE_RULES` covers how to call tools and how to satisfy gates. It never says to:
- find the **root cause** before editing,
- **search for every usage** of a function, CSS selector, id or global before changing it,
- **re-run** the reproduction after the fix.

"Fixed one thing, broke another" is what you get when shared code is edited without an impact check. Nothing in the prompt or the tools asks for one, and there is no `find_references` tool.

### R3. Regex intent routing misreads natural bug reports
`core/intent_signals.py` (37 regexes) and `core/turn_mode.py` set 12 boolean turn modes, and those modes change the tools, budgets and nudges. Probe at `5d8e0cd` (tiny workspace with `index.html`, `app.js`, `src/cart.py`):

| User prompt | Modes detected | `user_fix_intent` |
|---|---|---|
| "Why does the total in the cart show NaN after removing an item? Please fix it." | `scoped_edit_turn` | True |
| "The counter doesn't reset when I click the reset button" | *(none)* | **False** |
| "When I submit the form the page reloads and the data is lost" | *(none)* | **False** |
| "users say the dropdown menu closes immediately on mobile" | *(none)* | **False** |
| "src/cart.py raises KeyError when the cart is empty" | `scoped_edit_turn` | True |

Real users describe symptoms, not commands, so most real bug reports aren't recognized as fixes. The prefetch, `restore_file` blocking and fix-specific guidance all key off these regexes. Each new regex fixes one phrasing and misses ten others. This approach won't converge.

### R4. Harness nudges: one confirmed bug, and too many of them
- **Bug (confirmed by probe):** `ToolBatchGuidance.flush()` (`core/tool_batch_guidance.py`) calls `push_guidance()` once per queued note, and `push_guidance()` (`core/turn_guidance.py:39`) **replaces** the previous guidance message if the last message is one. So when several nudges are queued in one batch, **only the last survives**. Probe: queue A ("edit left syntax errors"), B (ladder), C (fix-plan focus). Only C reaches the model, and the most important nudge is silently dropped.
- Nudges are sent as `role: "user"` messages. A 30B-A3B model reads them as new user instructions that compete with the real task.
- Several nudges push the model to act too early:
  - "You read X 3 times. Edit with apply_patch or edit_file now, or finish." (`execution_loop.py:1688`)
  - the completion nudge after the first valid edit on "minimal/scoped" turns
  - the "Verification green — ending turn" short-circuit
- **Overfitting:** `execution_loop.py:1692-1716` hard-codes a nudge for `styles.css` + "sidebar" ("read near `.sidebar` ~line 240+"). That is a leftover from one specific test project. `core/` has **44 references to `styles.css`/`sidebar`/`slider` across 22 files**. Each one is a rule written for one case and applied to every user.

### R5. The context budget is too small for bug fixing
- Default `-c 24576` (`config.py:34`). `effective_llm_max_tokens` caps output at `ctx // 8` = **3072 tokens**. Usable prompt ≈ 24576 − 2560 reserve − 3072 − 1024 ≈ **18k tokens**, and the system prompt + ~2.9k tokens of tool schemas + project memory come out of that.
- Reading 2–3 related files of ~300 lines each fills it. Trimming or compaction then removes earlier reads. The model edits from memory, `old_string` misses, the ladder steers to `replace_lines`/`replace_block`, and the wrong span gets edited.
- A 3072-token output cap also truncates `write_file` on mid-size files (that's why `write_file_guard` exists).

### R6. The edit-failure ladder steers toward the riskiest tools
`core/edit_failure_ladder.py`: attempt 1 → `replace_block`/`replace_lines`; attempt 2 → `replace_block`/`replace_lines`; attempt 3 → "write_file a single scratch file". Line-number edits and heuristic block spans are exactly what edits the wrong region. The message also says "edit_file failed" when the failing tool was `apply_patch`.

### R7. Too many overlapping tools for a small model
There are 33 tools, including 6 ways to change a file (`edit_file`, `apply_patch`, `replace_lines`, `replace_block`, `write_file`, `fix_css_duplicate_selectors`) and several QA tools that only apply to web (`run_web_smoke`, `verify_runtime`, `ensure_runtime_verify`). Each extra choice is a chance to pick wrong. Professional agents use 1–2 edit primitives: Claude Code uses exact string replace + write, Codex uses one patch format.

### R8. Sampling isn't validated
Edit turns use `temperature 0.12` (`config.py:501`). Qwen's published recommendation for Qwen3-Coder is roughly `temperature 0.7, top_p 0.8, top_k 20, repetition_penalty 1.05`. Very low temperature can cause repetition loops on these models. The earlier review suggested lowering the temperature, which was a guess. **Don't guess either way: A/B test it with the eval (Phase 0).**

### R9. The harness is too complex to change safely (affects Cursor too)
- `AgentSession.run_turn` is **one function of ~1,750 lines** (`execution_loop.py:657-2405`), with 9 gate-counter types and dozens of local flags.
- **143** `os.environ.get` flags in `config.py`. 89 modules in `core/`.
- Each past fix added a flag, a nudge and a regex. Their interactions are untested and can't be reasoned about. This is also why fixes to mAgent break other parts of mAgent: the same "fixed one, broke another" problem, one level up.

### What is good (keep it)
- **Local-first security:** loopback-only, GGUF trust audit, protected paths, shell exfil guard, per-command confirmation, package-install prompts.
- **`edit_file` core:** exact match + uniqueness check + atomic write + BOM/newline preservation + backups + `/undo`.
- Transactional revert on syntax regression, gate baselines, stale-read digests, `after_excerpt` in edit results.
- Tool-call JSON healing and structured repair for llama. This is essential for local models.
- A fast test suite (~470 tests in ~9s).
- The eval shape: `check.py` + **`must_still_pass.py`** is exactly the right design for "fix without breaking". It just needs more fixtures and a live score.

---

## 2. Plan for Cursor

Rules for every PR:
- One concern per PR.
- `pytest tests -q` + `ruff check .` must pass.
- **After Phase 0, every PR that changes agent behavior includes the before/after live eval score in its description.** If the score drops, revert.

### Phase 0: Measure first (do this before anything else)
1. **Add 12+ bug-fix fixtures** to `evals/edit_repair/fixtures/`, each with `task.txt`, `check.py` and `must_still_pass.py`:
   - Python (4): off-by-one in a loop, KeyError on an empty dict, wrong default mutable arg, a function renamed in one module but not its caller. Include a `tests/` folder in the fixture project.
   - Node JS (3): async/await missing, wrong `this` binding, a shared util whose signature change breaks a second caller.
   - TypeScript (2): type error after an interface field rename; a null check missing.
   - Web (3): shared CSS class used by two components (fix one without breaking the other), event delegation, form submit reload.
   - **Write `task.txt` the way real users do**: symptoms, no file names, no "fix/edit" verbs in at least half of them ("The total shows NaN after I remove an item").
   - `must_still_pass.py` must test the *other* behavior that a careless fix would break.
2. Run `python scripts/run_edit_evals.py --live --runs 3` and store the summary in `evals/edit_repair/baselines/live_scores.json`: pass rate, regressions (`must_still_pass` failures), mean steps, mean time, and the model + llama args used. Commit the JSON only.
3. `git rm` the `live_run_*.txt` files and add them to `.gitignore`.
4. Turn trace: log every guidance message the harness injected (full text + which trigger) into the step trace, so a failing eval run shows what the model was told.

### Phase 1: Let the agent run the code (fixes R1)
1. **`run_tests` rewrite** (`tools/run_tests.py`):
   - Detect the runner from the project: `package.json` `scripts.test` (npm/pnpm/yarn by lockfile), pytest/unittest using the **project's** interpreter (`.venv`, `venv`, `poetry env info -p`, `uv`), `go test ./...`, `cargo test`, `tsc --noEmit` when there's a `tsconfig.json`.
   - Never use `sys.executable` for user projects.
   - Accept an optional `filter` (test name or file) so the model can run one test.
   - Return a structured result: `passed`, `failed: [test ids]`, `errors`, and a short tail of the output.
2. **Allow running detected check commands in EDIT permission**, with a one-time confirm per command (same UX as the shell allow-once): the detected test command, `node <file>`, `python <file>`, `npx tsc --noEmit`, eslint. Keep `run_terminal` free-form only in FULL.
3. **Regression gate:** at the start of an ACT turn in a project with detected tests, run the tests once (with a timeout; cache by file-digest set). At the end, if any test that passed at the start now fails, block "done" with the exact failing test ids and a short output tail. Compare by **test id**, never by message text.
4. Keep `runtime-verify`/console probe for static web, but trigger it on "web project + touched JS/HTML", not on regex intent.

### Phase 2: Teach the method (fixes R2)
1. Add a **Bug-fix procedure** block (≤ 15 lines) to `COMPACT_CORE_RULES`, applied to every ACT turn:
   ```
   When something is broken:
   1. Locate: search_in_files for the symptom (error text, element id, function/class name).
   2. Read the whole function/rule involved AND its callers/users.
   3. Before editing, state the root cause in one sentence.
   4. Impact check: before changing a function signature, shared CSS selector, HTML id,
      global variable, or exported name, call find_references and keep every user working.
   5. Make the smallest change at the root cause — not at the symptom.
   6. Re-run the reproduction or run_tests. If something that passed before fails now, fix it.
   7. Final reply: Root cause · What changed (files) · How verified (commands + result) · Not verified.
   ```
2. **New tool `find_references(symbol, path?)`:** word-boundary search across the workspace (respect `.gitignore`), returning `file:line: text`, grouped by file, capped. For CSS, also match `class="…symbol…"`, `classList.*('symbol')` and `querySelector('.symbol')`. For ids, match `#id`, `getElementById('id')` and `id="id"`.
3. Extend `report_issues` (fix plan) with `root_cause` and `references_checked: [paths]`. Mark an issue **done** only when its verification ran and passed (tests, runtime-verify, or an explicit reproduction command). Syntax passing alone doesn't count. Don't auto-mark issues that have no file.

### Phase 3: Stop the harness from talking over the model (fixes R4, R6)
1. **Fix the nudge-overwrite bug:** `ToolBatchGuidance.flush()` must merge all queued notes into **one** guidance message, deduped and ordered by priority (syntax errors on edited files > test regressions > edit failure > everything else), capped at ~600 chars. Add a test with 3 queued notes asserting all 3 (or the top-priority ones) reach the model.
2. **Attach per-tool hints to the tool result** (e.g. a `"hint"` field in the tool's JSON) instead of separate `role:"user"` messages. Use `role:"user"` guidance only for end-of-turn gate failures.
3. **Delete premature-action nudges:** "read N times → edit now", the completion nudge "reply done", and the `styles.css`/sidebar nudge (`execution_loop.py:1692-1716`).
4. **Remove project-specific hard-coding:** `grep -rnE "styles\.css|scripts\.js|sidebar|slider" core/` (44 hits, 22 files). Generalize each one or delete it. Rule: core code must never name a file, selector or widget from a test project.
5. **Rewrite the failure ladder** (`core/edit_failure_ladder.py`):
   - attempt 1 → "The current text near your target is shown in `closest_excerpt` (lines X–Y). Copy 3–8 exact lines from it into `old_string`."
   - attempt 2 → include the fresh `read_file` of that window in the tool result itself (no extra model step).
   - attempt 3 → stop, tell the user which file and snippet failed.
   - Never suggest `replace_lines` or a scratch `write_file`. Use the real tool name in the message.

### Phase 4: Simplify routing, tools and code (fixes R3, R7, R9)
1. **Routing:** replace the 12 regex turn modes with the **user-selected** modes that already exist: ASK (read-only), ACT (default), PLAN.
   - Never silently remove edit tools based on a regex. If a request looks read-only, the model can just not edit.
   - One default step budget (e.g. 40), extended by +10 while the turn is making progress (new edits or new passing checks), capped.
   - Keep `intent_signals` only for non-critical UI hints, or delete it.
2. **Tool set:** default to about 15 tools:
   - read: `project_tree`, `list_directory`, `read_file`, `search_in_files`, `find_references`, `outline_file`
   - write: `edit_file`, `write_file`, `create_directory`, `move_file`/`rename_file`, `delete_file`
   - verify: `run_tests`, `validate_syntax`, `run_terminal` (FULL only)
   - git: `git_status`, `git_diff`
   - plan: `update_plan`

   Make the rest conditional: web tools only in static-web projects; `apply_patch`, `replace_lines`, `replace_block`, `read_block` behind a flag (evaluate with the score); `run_edit_evals` only in the mAgent repo; skills/backups tools only when used. **Measure with the eval before and after; keep whichever scores higher.**
3. **Refactor `run_turn`** (pure refactor, no behavior change; add characterization tests first using a fake LLM client that returns scripted tool calls):
   - `_call_model(...)`: streaming, fallback, recovery, tool-JSON hardening.
   - `_execute_tool_call(...)`: a pipeline of pre-checks (confirm → file scope → read-before-edit → preview → redundancy) → execute → post-hooks (digests, pins, fix plan, touched paths).
   - `_run_end_gates(...)`: a list of gate objects with one interface (`evaluate() -> pass | retry(nudge) | fail(error)`).
   - Target: `run_turn` < 200 lines.
4. **Config:** group the 143 env flags.
   - Delete flags whose default never changed and that no profile overrides.
   - Keep profiles (`default`, `power`).
   - Delete `_LEGACY_CORE_RULES` when the compact prompt is the only path.

### Phase 5: Use the model better (fixes R5, R8)
1. **Context:** raise the default to `-c 49152` (power: `65536`) with flash attention and q8 KV cache (`-fa on -ctk q8_0 -ctv q8_0`; check exact flag syntax against the bundled `llama-server --help`, since it changes between llama.cpp builds). Check memory use on the target PC first; this depends on hardware, so keep 24576 as the fallback profile for 16–24 GB machines.
2. **Output cap:** change `effective_llm_max_tokens` from `ctx // 8` to `max(8192, ctx // 6)`, capped by `LLM_MAX_TOKENS`.
3. **Sampling:** expose `top_p`, `top_k`, `repeat_penalty` in config and pass them through to llama-server. A/B test current (`0.12`) vs Qwen-recommended (`0.7 / 0.8 / 20 / 1.05`) with 3 runs each on the eval. Pick by pass rate and regressions.
4. **Prompt cache:** llama-server reuses the KV cache for an unchanged prefix. Check whether `trim_messages()` (called after every tool batch) rewrites *older* messages each step, and whether `refresh_system_prompt()` changes the system prompt mid-turn. Either one invalidates the cached prefix and makes every step re-process the whole prompt. Prefer trimming in larger, infrequent chunks; keep the system prompt and tool list byte-stable within a turn. Measure time-to-first-token per step before/after.

### Phase 6: Feedback to the user
1. Final reply template on ACT turns that edited files (enforced by the prompt; checked by a light gate only for presence of the sections):
   **Root cause** · **What changed** (files) · **How I verified** (commands + pass/fail) · **Not verified / risks**.
2. When a gate blocks "done", show the user one plain sentence ("2 tests that passed before now fail: test_total, test_remove"), not internal gate names.
3. Show the fix plan (issues + status) in the sidebar while the turn runs.

---

## 3. Success criteria
- Live eval: ≥ 70% pass rate on the new bug-fix fixtures with **0 `must_still_pass` regressions** over 3 runs. Report this score in the README.
- Natural-language bug reports (no file names, no "fix" verb) behave the same as explicit ones.
- No core code references a specific test project's files or selectors.
- `run_turn` < 200 lines; config flags reduced by at least half.
- 0 failing tests on Windows **and** macOS/Linux CI.
