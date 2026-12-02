# Harness reliability — execution plan

Status: **P0–P1 + items 9–10 implemented** (tool schema compaction, eval plumbing hygiene, two new fixtures). Live edit-repair baseline remains maintainer-only when llama is up.

## What already works (keep)

- Transactional syntax revert on regression (`MAGENT_EDIT_REVERT_ON_SYNTAX_REGRESSION`).
- `after_excerpt` on successful edits (`enrich_edit_result`).
- Compact system prompt + lower sampling on edit turns.
- CI: full pytest + ruff (maintainers should record live edit-repair baseline when llama is up).

---

## P0 — Critical harness bugs (do in this order)

### 3. False “no meaningful code change” on every edit — **DONE** 

**Root cause:** `core/edit_result_enrich.py` set `warning` whenever `EDIT_NO_PROGRESS_ENABLED`, without checking `is_no_progress_edit()`.

**Fix:** Only attach warning when `no_progress` is true.

**Tests:** Add `tests/test_edit_result_enrich.py` — successful edit that changes logic must not include `no_progress` / warning.

---

### 4. Gate baseline treats moved line numbers as new failures

**Symptom:** Pre-existing syntax error on line 4 → after edit, same error on line 6 → baseline calls it “new” and nudges the model.

**Root cause:** `turn_baseline.py` compares error strings literally (`before_errs` set). Validators embed line numbers in messages.

**Plan:**

1. Add `normalize_syntax_error_message(msg: str) -> str` — strip `line N`, `Ln N`, `:N:` patterns, collapse whitespace (per language family if needed).
2. Use normalized keys in `filter_syntax_gate_with_baseline` and `split_syntax_failures`.
3. Optional: store stable `error_code` from validators where available.
4. Tests: baseline `{line 4: unexpected token}` vs `{line 6: unexpected token}` → pre-existing, not blocking.
5. Flag: keep `MAGENT_GATE_BASELINE=1`; no new flag unless bisect needed.

**Files:** `core/turn_baseline.py`, `tools/verification.py` (if centralizing), `tests/test_turn_baseline.py` (new or extend).

---

### 1. Fuzzy auto-apply edits the wrong span — **DONE** ✓ (default off)

**Symptom:** Missing CSS rule → closest block replaced → valid syntax → success.

**Root cause:** `try_fuzzy_auto_replace` in `core/edit_fuzzy_match.py` + `EDIT_FUZZY_AUTO` default on.

**Plan:**

1. **Immediate:** Default `MAGENT_EDIT_FUZZY_AUTO=0` in `config.py`; document in README.
2. Keep fuzzy **hints** (`closest_excerpt`, `closest_diff`) on `edit_file` failure — no silent apply.
3. After live edit-repair baseline shows improvement, consider opt-in auto only when:
   - score ≥ 0.95,
   - single candidate,
   - CSS context lines match selector name, etc.
4. Tests: wrong-rule proximity must not auto-apply when flag off; hint still returned.

**Files:** `config.py`, `tools/filesystem.py`, `tests/test_edit_fuzzy_match.py`.

---

### 2. `read_block` / `replace_block` wrong spans — **DONE** ✓ (first pass)

**Symptoms:** `.title` → `.card .subtitle`; HTML ends at first inner close; `}` inside JS string breaks brace walk.

**Root cause:** `tools/block_resolve.py` — CSS partial name match, HTMLParser depth, naive `_brace_span` counting all `{`/`}`.

**Plan:**

1. **CSS:** Require selector match at rule boundary; rank by specificity; reject if query is ambiguous (>1 rule).
2. **HTML:** Track open tags with stack; ignore `}` in strings — use JS/CSS dedicated paths already split by extension.
3. **JS:** Brace span with string/comment lexer (reuse or share with `patch_apply` / syntax helpers).
4. Tool result: return `matched_selector`, `start_line`, `end_line`, `confidence` / `ambiguous: true` → force model to confirm.
5. Tests: fixtures for each failure mode in `tests/test_block_tools.py` (extend).

**Files:** `tools/block_resolve.py`, `tools/block_tools.py`, tests.

---

## P1 — Medium issues (after P0)

### 5. Edit-repair tooling leaks into user workspaces — **DONE** 

**Symptoms:** Any repo with `core/` or `tools/` treated as harness; “verify my changes” runs evals.

**Plan:**

1. `harness_paths_touched` → only when `workspace_is_magent_install(workspace)` (e.g. `scripts/run_edit_evals.py` at repo root + `main.py` or package marker), not mere folder names.
2. Tighten `_EDIT_EVAL_INTENT`: remove broad `verify\s+(my\s+)?(edits|changes|project)\b` or require `edit-repair` / `eval` / maintainer phrase + magent repo.
3. Auto-verify at turn end: never run fixture plumbing on non-install workspaces.
4. Tests: temp project with `core/foo.py` must not trigger harness mode; “verify my nav changes” must not hijack.

**Files:** `core/edit_evals_autocheck.py`, `tools/run_edit_evals.py`, tests.

---

### 6. Fix plan marks issue done too early

**Symptom:** `mark_issue_done` when `syntax_valid` + file path matches — not when behavior fixed.

**Plan:**

1. Mark done only if: syntax valid **and** (runtime verify passed for that path **or** model called `report_issues` with status for that id **or** issue explicitly tied to syntax-only problem).
2. Default: do not auto-mark on first edit; mark on `validate_syntax` all-clear **and** user-named gate passed.
3. Tests: `tests/test_fix_plan.py` — edit file, syntax ok, runtime still fail → issue stays open.

**Files:** `core/fix_plan.py`, `core/execution_loop.py`.

---

### 7. Runtime verify / bootstrap (recent fixes — verify in plan)

Already addressed in tree (brace `when_touched`, container sliders, delegation audit). **Follow-up:** document in `RUNTIME_VERIFY.md`; refresh user project yaml on next repair turn.

---

### 8. MCP security — **DONE** ✓ (lazy connect)

**Plan:** Lazy-connect MCP only after explicit enable + first `mcp__*` call confirm; never spawn on workspace open. Document in `MCP.md`. Optional: doctor warns if `mcp.json` present and `MAGENT_MCP=0`.

---

### 9. Tool schema size (~3.4k tokens) — **DONE** ✓

**Shipped:** `core/tool_schema_compact.py` compacts descriptions (strips nested parameter docs) + drops maintainer-only `run_edit_evals` outside the mAgent install; env `MAGENT_TOOL_SCHEMA_COMPACT`, `MAGENT_TOOL_SCHEMA_MAX_DESC`, `MAGENT_TOOL_SCHEMA_TOKEN_BUDGET_WARN` (~2900 est. tokens vs ~3350 raw). Measure: `python scripts/prompt_token_estimate.py`. Tests: `tests/test_tool_schema_compact.py`.

---

### 10. Eval corpus + hygiene — **DONE** ✓ (fixtures + plumbing sanitize)

**Shipped:**

1. Fixtures `js_delegate_data_index`, `css_wrong_rule_target` (+ plumbing via `sanitize_eval_output`).
2. Regenerate: `python scripts/run_edit_evals.py --plumbing-only --write-plumbing-baseline` (no machine paths in `plumbing.json`).
3. Playwright contrast tests skip when Chromium cannot launch.
4. `load_mcp_servers` note avoids `relative_to` crash on out-of-workspace config paths.

**Maintainer:** live baseline `python scripts/run_edit_evals.py --live --runs 3 --write-baseline`; do not commit `live_run_*.txt`.

---

## Suggested commit sequence

| # | Commit theme | Depends on |
|---|----------------|------------|
| 1 | fix: no_progress warning only when detected | — **landed** |
| 2 | fix: baseline syntax errors ignore line numbers | — |
| 3 | change: default fuzzy auto-apply off | — |
| 4 | fix: block_resolve ambiguity + JS string braces | 3 optional |
| 5 | fix: edit eval scope to magent install only | — |
| 6 | fix: fix_plan done criteria + runtime gate | 4 optional |
| 7 | docs: RUNTIME_VERIFY + this plan status | — |

Each commit: `pytest tests/ -q --ignore=tests/golden` + `ruff check .`.

---

## Success criteria

- User project with `core/` folder: no harness eval hijack.
- Correct edit: no false `no_progress` warning.
- Pre-existing syntax error with shifted lines: not nudged as new.
- `edit_file` miss on CSS: no silent fuzzy replace (default); helpful closest diff only.
- `replace_block` on ambiguous selector: error, not wrong span.
- Live edit-repair baseline recorded post-change (maintainer machine).