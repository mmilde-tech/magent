# mAgent Review 12: core (terminal) and Desktop

Date: 2026-12-12 · Core HEAD `89c9cbf` · Desktop HEAD `b7be2a2` (v0.3.48)
Scope: full setup check of the core, the edit tools ("edit exactly where needed"), how close it is to Claude Code, and a first review of mAgent Desktop.

How it was checked:
- Core: read the code, ran the full test suite in a scratch venv, and ran hands-on probes of the edit tools.
- Desktop: read-only review of the code. Nothing was built or run. The two critical bridge findings (D1, D2) were confirmed by reading `server.py` directly.

---

## Part A — Core (terminal mAgent)

### Status
- Tests: **538 passed, 4 skipped, 0 failed.** This needed a manual workaround for A1 (below).
- Review 11 items are still fixed.
- `evals/edit_repair` has 12 fixtures.
- **Still no live score.** `evals/edit_repair/baselines/live_scores.json` has `recorded_at: null` and `runs: 0`. This was flagged as top priority in Reviews 6 to 11.

### A1 — Fresh install fails (HIGH, verified)
`requirements.txt` and `pyproject.toml` pin `rich>=13.7.0,<14` and `textual>=8.0.0,<9`. But textual 8 requires `rich>=14.2.0`, so `pip install -r requirements.txt` fails with ResolutionImpossible.

Existing venvs keep working, but any new machine fails, and so does any Desktop install that sets up the core from scratch.

**Fix:** change the pin to `rich>=14.2,<15` in both files. Add a CI job that installs into a clean venv.

### A2 — The stale-file guard is switched off in practice (HIGH, verified by probe)
`READ_BEFORE_EDIT_AUTO_SATISFY=1` is the default. When an edit is blocked, `execution_loop.py:1570-1583` calls `auto_satisfy_read_before_edit`, which records the *current* disk digest and lets the edit through. That includes edits blocked because the file changed on disk after the model read it.

Probe:
1. The model read the file.
2. The user then edited line 3 in their IDE.
3. The stale gate correctly returned "changed on disk".
4. Auto-satisfy cleared it, and `replace_lines` went ahead.

So the protection exists but never blocks anything. The same is true of the read-before-edit rule itself: any file counts as read.

**Fix:**
- Never auto-satisfy a *stale* block. Only auto-satisfy "never read", and only for `edit_file` (exact match is safe).
- For `replace_lines`, `write_file` on an existing file, and `replace_block`, require a real read whose digest still matches.

### A3 — `replace_lines` edits the wrong lines after any earlier edit (HIGH, verified by probe)
`replace_lines` trusts line numbers without checking them. Probe:
1. The model read the file.
2. The model inserted 2 lines at the top with `edit_file`. The digest refreshes after the model's own edits, so no guard fires.
3. The model called `replace_lines(5,5)` using the numbers from its first read.

Result: line 3 was overwritten (the user's change was destroyed), and the real target, line 5, was untouched. Edit results report `line_shift`, but local models often ignore it.

**Fix (pick one):**
- (a) Add a required `expected_old` (or a hash of the old lines) to `replace_lines` and reject the call on mismatch.
- (b) Hide `replace_lines` from the model.

Claude Code has no line-number edit tool, for exactly this reason.

### A4 — Too many ways to edit (MEDIUM, design)
The model sees `edit_file`, `apply_patch`, `replace_block`, `replace_lines`, `write_file` and `fix_css_duplicate_selectors`. Each has its own matching rules: exact, relaxed whitespace, fuzzy hint, selector span, and line numbers. For a local model, every extra tool is another chance to choose wrong. Claude Code reaches its accuracy with one Edit tool (exact match, must be unique, else error) plus Write.

**Recommendation:**
- Make `edit_file` the only edit tool. Add an `edits: [{old_string,new_string}]` array so several changes to one file apply atomically: all or nothing.
- Keep `apply_patch` and `replace_block` internal, or behind a flag, for evals.
- Measure the change with the edit-repair eval before and after (see A9).

### A5 — Reading is not yet set up for targeted edits (MEDIUM)
The goal is "edit where needed without reading whole files". The pieces exist (`read_block`, `outline_file`, `find_references`, start/end lines), but these defaults push the model back to whole-file reads:
- `read_file` returns content **without line numbers** by default (`line_numbers: False`). Claude Code always numbers lines, so the model can follow search hit → read a slice → edit.
- `search_in_files` strips indentation from hits (`line.strip()`), so the model can't copy an exact `old_string` from a search result and has to re-read. It is also capped at 5 hits per file and 40 files, has no file-type/glob filter and no context lines, and ignores `.gitignore` (it searches `dist/` and `build/`).
- The read-before-edit window is **per turn** (`paths_read_this_turn`). Every new user message starts from zero, so the model re-reads files it already has. Claude Code tracks reads for the whole session and checks the file's modification time.
- `TOOL_READ_FILE_MAX_CHARS=12000` cuts reads in half silently ("…lines omitted…"). That's fine, but the model then often re-reads the whole file.

**Recommendation:**
- Number lines by default.
- Keep indentation in search hits and add `glob`, `context_lines` and `files_only` options.
- Respect `.gitignore`.
- Track reads per session with a digest check (A2 fix).
- Update the system prompt to: *"search → read_file(start,end) around the hit → edit_file. Read whole files only when they are under ~200 lines."*

### A6 — Edits are reported as fact, even when fuzzy (LOW/MEDIUM)
`EDIT_FILE_RELAXED_MATCH=1` (whitespace-relaxed) is on by default, and the result says `match_mode: relaxed…`. Good: `after_excerpt` and `line_shift` are returned. Still, the "Changes" summary at the end of a turn should list any edit that was not an exact match, so the user knows which edits to double-check. That matters for trust.

### A7 — Complexity keeps growing (MEDIUM, maintainability)
- `run_turn` is now about **1,856 lines** (1,640 at Review 8).
- **183** `MAGENT_*` environment flags (163 at Review 9).
- 102 modules in `core/`.

Each fix adds a flag and a nudge, and nothing gets removed. This is the main long-term risk to "accurate and trustworthy": nobody can predict how 183 switches interact.

**Recommendation:**
- Freeze new flags.
- Split `run_turn` into steps: setup, model call, tool dispatch, gates, finalize.
- Delete flags that have kept their default for 30+ days.
- Hardcoded web nudges (`styles.css`/`sidebar`) still appear in 9 core files.

### A8 — Desktop depends on core internals with no contract (MEDIUM)
The Desktop bridge imports about 20 core modules, including the private `interface.commands._rebuild_messages`. The core's UI contract test does not cover the Desktop's `BridgeAgentUI`, so a core refactor can break the Desktop without any test failing.

**Fix:** add a small public `core/api.py` (session create/resume, run_turn, cancel, permission, UI protocol) plus a contract test in the core repo that runs a fake `BridgeAgentUI`.

### A9 — Still no measurement (HIGH, process)
There is no recorded live score, so nobody can tell whether a change made editing better or worse.

**Before any of A2–A5:** run `python scripts/run_edit_evals.py --live --runs 3 --write-baseline` on the Windows PC, commit the result, then re-run after each phase.

---

## Part B — mAgent Desktop

**Overall:** the UI is further along than expected. It has streaming, diffs after writes, cancel, a prompt queue, session resume and a context meter. Approvals are enforced in the core, not only in the UI. The weak spots are the local bridge's security and process lifecycle.

### Critical (fix before sharing the installer with anyone)
- **D1 — Any website can control the agent.**
  - The bridge WebSocket (`bridge/.../server.py:353`) accepts every connection: no token and no Origin check. Browsers let any web page open `ws://127.0.0.1:18742/ws`.
  - Such a page can send `set_permission: full` and then `chat`.
  - It can also take over the socket and answer pending approvals. That means drive-by shell commands on the user's machine.
- **D2 — Any website can read workspace files.**
  - CORS is `allow_origins=["*"]` (`server.py:~309`), so any site can read `/api/workspace/file?path=.env`.
  - There is no Host-header check, so DNS rebinding also works.
- **Fix for both:**
  - Electron generates a random token at each launch and passes it to the bridge (environment variable) and to the renderer (preload).
  - The bridge requires the token on `/ws` and `/api/*`, allows only the app's own Origin, checks Host, and removes `*`.
  - Apply the core's protected-path rules (`.env`, keys) to the file API.
  - *Have a person review the security fix before you release it.*

### High
- **D3 — "Allow always" on any prompt switches the session to FULL shell access** (`server.py:521-526`). Even a "run project tests" approval escalates everything. Only escalate for the shell-access prompt, and word the button so it says what it does.
- **D4 — Cancel doesn't stop a turn that is waiting for approval.** The turn thread waits up to 600 s (`bridge_ui.py:323`). The UI shows idle while the server is still busy. Cancel should deny any pending approvals.
- **D5 — Quitting from the menu leaves the bridge and llama-server running.** Cleanup only runs on `window-all-closed` (`main.cjs:441`). Add `before-quit`/`will-quit` handlers and a single-instance lock. A second instance currently takes over the first one's socket and can kill its llama-server.
- **D6 — No version handshake.** `/health` has no version, and Electron reuses any healthy bridge on port 18742. After an upgrade, a leftover old bridge serves the new UI. Add `protocol_version`, `core_version` and `bridge_version` to `/health` and to a `hello` message, and restart the bridge on mismatch.
- **D7 — Bridge errors are hidden in installed builds.** Its stdout and stderr are discarded, and the error dialog shows hardcoded `E:\work` paths. Write a log to `userData/logs` and show the last lines in the dialog.
- **D8 — Links open new Electron windows with the app's privileged preload.** There is no `setWindowOpenHandler` or `will-navigate` guard, and Markdown uses `target=_blank`. Send links to the system browser with an http/https allowlist.

### Medium
- **D9 — The UI ignores many server events:** `tool_result`, `busy_prompt`, `help`, `memory`, `gate`, `fix_plan`, `timeline`, `read_before_edit`. As a result:
  - Tool outcomes are never shown.
  - `/help` and `/memory` show nothing.
  - A message sent right after cancel is lost silently.
- **D10 — A bridge restart leaves the UI stuck.** After the bridge restarts, the UI never re-inits, and every message fails with "Send init first".
- **D11 — Session changes are allowed while a turn is running.** `init`, `new_session`, `delete_session` and `set_workspace` have no busy guard.
- **D12 — The workspace path check is weak.** `_safe_rel` compares path prefixes, so a sibling folder like `C:\proj-secrets` passes for workspace `C:\proj`. Use `is_relative_to`.
- **D13 — The app loads code from the internet.** Monaco loads from the jsdelivr CDN and the icons from Google Fonts, and there is no CSP. The editor and icons break offline, and remote code runs in the privileged window. Bundle both locally.

### Low
- 96 MB installer committed to git (`release/*.exe`). Use GitHub Releases instead.
- No tests, lint or `tsc` in the build.
- No auto-update or code signing. Windows SmartScreen will warn users.
- Electron 33 may be end-of-life (not checked against the current support list).
- `SETUP_GUIDE.html` and `setup-guide-docs.js` are copied in both repos and have drifted apart.
- The UI hardcodes `MAX_QUEUED_PROMPTS=3`.

### Closer to Claude Code (UX)
- Per-edit approve/reject **before** writing (optional mode).
- Rewind/undo per turn, using the existing backup store.
- A visible tool-output panel.
- A list of changed files with exact versus fuzzy match marked (see A6).

---

## Suggested order
1. **D1, D2, D3:** secure the bridge. Do this before anyone else installs it.
2. **A1:** the install pin. One line.
3. **A9:** record the live baseline score.
4. **A2, A3:** make the guards real. Then **A4, A5:** one edit tool, numbered reads, better search. Re-score after each.
5. **D4–D8, A8:** lifecycle, versioning and the core↔desktop contract.
6. **A7:** flag freeze and `run_turn` split. Then D9–D13 and the UX items.
