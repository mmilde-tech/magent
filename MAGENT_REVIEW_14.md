# mAgent Review 14: checking the Review 13 fixes

Date: 2026-12-13 · Core `71ca5d6` · Desktop `7c15161` (v0.3.49)

How it was checked:
- Core: full test suite in a scratch venv, plus the same edit-tool probes as Review 13.
- Desktop: read the code. The app was not built or launched.

Tests: **551 passed, 4 skipped, 0 failed.**

## Scorecard (Review 13 items)

| Item | Status | Evidence |
|---|---|---|
| N1 batch edit all-or-nothing | ❌ Still open | Probe: edit 1 OK, edit 2 not found → `success: False`, but the file **keeps edit 1**. |
| N2 copied line numbers | ✅ Fixed | Probe: `old_string="2:     return 1"` → edit lands. The error text now offers `copy_this_old_string`. See N10 for a small refinement. |
| N3 version trap | ⚠️ Avoided by hand | `version_info.py` was bumped to 0.3.49 manually. Nothing syncs it automatically, and the leftover-bridge token lockout is still there. |
| N4 terminal `/clear`, `/new` keep the read record | ❌ Open | No reset in `interface/commands.py`. |
| N5 contract test is a fake | ❌ Open | Still tests `FakeBridgeAgentUI(CaptureUI)`. |
| N6 live score | ⚠️ In progress | `live_run_checkpoint.json` has 10 of 36 runs. All 10 fixed and 0 regressed, but they took 14–25 steps each, and see N11. `live_scores.json` is still the skipped run from 12 Dec. |
| N7 auth rejects return 500 | ❌ Open | |
| N8 token in log | ❌ Open (unverified) | |
| D10 stuck after bridge restart | ❌ Open | |
| Desktop ↔ core model switch | ✅ Matches | The Desktop's `session_api` calls `core.model_switch.list_models_payload` and `switch_session_model`. Both now exist in the core. |
| Installer in git | ❌ Worse | The 0.3.49 .exe is committed too: about 200 MB of installers in the history now. |

## New findings

### N9 — Switching model during a running task kills the model server (HIGH, verified by reading code)
- `switch_session_model` now calls `llama_server.switch_coder_model`, which **stops and restarts** llama-server.
- The Desktop's `set_model` handler (`server.py:619`) has no busy guard.
- The model picker is only disabled when disconnected (`App.tsx:700`), not while busy.

So picking a model mid-task pulls the server out from under the running turn. The turn fails part-way, possibly between two edits of a multi-step fix.

**Fix:**
- Add `_session_mutation_blocked(hub)` to `set_model`.
- Disable the picker while `busy`.
- In the core, refuse `switch_coder_model` while a turn is running. That protects the terminal too.

### N10 — Line-number stripping runs before the exact match (LOW)
`prepare_edit_quote` strips `^\d+: ` prefixes **before** looking for the raw text. A file whose lines genuinely start with `200: ` at column 0 (YAML with numeric top-level keys, plain text data) would have that text stripped from `old_string` and `new_string`. The uniqueness check makes damage unlikely, but it's backwards.

**Fix:**
- Try the raw quote first. Strip only if it isn't found.
- When the stripped version is used, report it as `match_mode: "stripped_line_numbers"` (it currently says `exact` plus a side flag).

### N11 — Live checkpoint data looks incomplete (LOW/MEDIUM)
All 10 checkpoint rows have `elapsed_sec: 0.0`, and `model` is `null`, even though the current runner records both. Either the checkpoint came from an older runner version, or the resume path rebuilds rows without these fields. Make sure the final `live_scores.json` records the model name and real times. Without the model name, scores from different models can't be compared.

Also worth noting: 14–25 steps for small one-bug fixtures is a lot. Once the full score exists, the next goal is fewer steps, not only a higher fix rate.

### N12 — `write_file` content aliases include `data` and `value` (LOW)
`tool_call_heal` now maps `data`, `value`, `code`, `body` and others to `content`. This is reasonable for local models. But only apply an alias when `content` is missing **and** exactly one alias key is present, so a stray field never becomes the file body.

## Suggested order
1. N9 (model switch mid-task).
2. N1 (atomic batch: still the main trust gap in editing).
3. Finish the live run (N6/N11) and commit `live_scores.json` with the model name.
4. N3 automation and the token lockout.
5. D10, N4, N5.
6. N7, N8, N10, N12.
7. Move installers out of git.
