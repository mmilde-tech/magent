# mAgent — Review & Improvement Plan

> Hand-off document for Cursor AI. Originally a read-only review; **superseded in part** by `SUGGESTIONS.md` / `SUGGESTIONS_ROUND2.md` and ongoing fixes. Use those for current bug/status lists.
> Goal of mAgent: a fully local/offline AI agent using models from LM Studio that can create, read, edit, write, delete and run things in a project.
> Cursor: work through the tasks below **in order**, one task per commit, and ask before large refactors.

**Recent (Windows batch, macOS deferred):** context trim + LM Studio ctx sizing, `read_file` line ranges, persistent backup log, shell confirm + allowlist, shorter web prompt when no `index.html`, env overrides for LM Studio, core tests + `docs/SHELL_SAFETY.md`. User docs: `README.md`, `SETUP_GUIDE.html` (edit the HTML directly).

---

## 1. Project summary

- Python terminal app (~11.5k lines). Talks to LM Studio at `127.0.0.1:1234` via the OpenAI-compatible API. No cloud.
- Agent loop in `core/execution_loop.py`: model picks tool → `core/tool_registry.py` runs it → result goes back to the model.
- UI: Textual (`interface/textual_app.py`) or classic Rich mode.
- Modes: PLAN (no tools), ASK (read-only tools), ACT (all tools per permission).
- Permissions: READ_ONLY / EDIT / FULL (`security/permissions.py`).
- Tools: list, tree, read, write, edit, rename, move, delete, search, create dir, git (status/diff/log/commit), shell, validate_syntax, run_web_smoke.
- Layout: `core/` (loop, LLM, context), `tools/`, `security/`, `memory/`, `interface/`, `docs/`, `tests/`.

## 2. What is already good (keep it)

1. **Trust gates for weak local models** (`core/turn_integrity.py`, syntax gate, verify gate): block "done" if no real file write happened, if edited files still fail syntax, or if the model promised work without tool calls.
2. **Safety layers**: workspace path guard (`security/workspace_guard.py`), automatic backups before writes (`security/backups.py`), confirmation for delete / package installs / git commit, ASK mode removes write tools from the schema entirely.
3. **Rich feature set**: project memory, resumable sessions, diffs after edits, vision review of screenshots, token/speed readout, interrupt/queue dialog.
4. **Clean structure and docs** (`docs/TRUST_AND_VERIFICATION.md`, setup guide, central `config.py`).

## 3. Problems and tasks

### Priority 1 — Must fix: Windows-only assumptions (dev machine is macOS)

> **Deferred** — ship Windows-first; tackle this when developing on macOS.

- [x] Platform shell (`core/shell_runtime.py`), dynamic shell name in prompt/tools, mixed Unix/Windows risky patterns.
- [ ] Further macOS polish: `run.sh`, setup guide parity, terminal env on macOS.
- [ ] Add `run.sh` (create `.venv`, install requirements, `playwright install chromium`, run `main.py "$@"`). Keep `run.bat` / `run.ps1`.
- [ ] Update `README.md` and `SETUP_GUIDE.html` with macOS/Linux instructions.
- [ ] `core/terminal_env.py` — check that Cursor/VS Code detection works on macOS.

### Priority 2 — Tests for the core (currently untested)

Existing tests only cover ask mode, contrast, empty-reply, stream stats, verify prompt. They use `unittest`.

- [x] Add tests for `tools/filesystem.py`: write, edit (not found, CRLF), line-range read, move (see `tests/test_filesystem.py`).
- [x] Add tests for `security/workspace_guard.py`: `..` escape (see `tests/test_workspace_guard.py`).
- [x] Add tests for `security/backups.py`: persist log + rollback (see `tests/test_backups.py`).
- [ ] Add tests for `security/confirm.py`: delete, risky shell, package install, commit.
- [ ] Add tests for `tools/terminal.py`: permission denied, blocked patterns, timeout, output truncation.
- [x] Add tests for `core/context_manager.py`: trim + tool shrink (see `tests/test_context_manager.py`).
- [x] Add `requirements-dev.txt` (pytest optional); tests runnable with `python -m unittest discover -s tests`.

### Priority 3 — Shell safety

Current confirmation is regex-on-text and easy to bypass (`rm -r -f`, `find -delete`, `python -c "shutil.rmtree(...)"`). FULL mode is effectively unrestricted and not limited to the workspace.

- [x] `SHELL_CONFIRM_EVERY` + session allowlist for repeated exact commands (`config.py`, `security/confirm.py`).
- [x] Strengthen risky-pattern detection (`find -delete`, `sudo`, `shutil.rmtree`, etc.) + extra blocks in `terminal.py`.
- [ ] Reject commands whose referenced absolute paths resolve outside the workspace (best effort).
- [x] Document limits in `docs/SHELL_SAFETY.md`.

### Priority 4 — Context handling

`core/context_manager.py` drops the oldest messages after a fixed 120,000 characters. It ignores the loaded model's real context length and never summarises.

- [x] `lmstudio.model_context_tokens` + `effective_context_char_limit` in `core/context_manager.py`.
- [x] `CONTEXT_LIMIT_TOKENS` / `CONTEXT_LIMIT_CHARS` / env `MAGENT_CONTEXT_*` in `config.py`.
- [x] Truncate large old `tool` messages before dropping turns.
- [x] UI status warnings via `trim_messages` + `on_warn`.
- [x] `/doctor` model heuristic lines (`core/model_health.py`).

### Priority 5 — Missing tools for a "does everything" agent

- [x] `read_file` with `start_line` / `end_line` / `line_numbers`.
- [x] `search_in_files` regex + ignore_case (P2); `replace_lines`, `run_tests` tools.
- [ ] `find_files` (glob by name) tool.
- [ ] `delete_directory` (confirmation required, backed up or moved to a trash folder inside backups).
- [ ] Agent task list tool (`todo_write` / `todo_read`) so small models keep track of multi-step jobs.
- [ ] Optional, off by default: web fetch / docs lookup behind a clear config switch (project is offline-first).
- [ ] Optional: run independent read-only tool calls in parallel.
- [ ] Optional: external tool support (MCP) — only after the basics above.
- [x] Persist backup change records to `backups/<hash>/changes.jsonl`.

### Priority 6 — Code health

- [ ] `core/execution_loop.py` (929 lines): `trim_context` is called in ~12 places and retry logic is deeply nested. Split into smaller modules (e.g. gates, tool execution, LLM turn, retry policy) and call trimming once per iteration. Do this **after** tests exist (Priority 2).
- [x] Web rules in system prompt only when `index.html` exists (`SYSTEM_PROMPT_WEB_RULES`, `core/conversation.py`).
- [x] `memory/global_memory.py` explicit `Path` import.
- [ ] `core/execution_loop.py` refactor (split modules) — still TODO after more tests.
- [ ] Add `pyproject.toml` with ruff (lint + format) and pinned/min-max versions in `requirements.txt`.
- [ ] Add a simple CI (GitHub Actions): install, ruff, unittest.
- [ ] Repo hygiene: remove `.DS_Store` (already in `.gitignore`), decide between `magent.jpg` and `magent.png`. (`rename-to-magent.ps1` removed.)
- [x] `MAGENT_LM_STUDIO_HOST` / `MAGENT_LM_STUDIO_API_KEY` environment variables.

### Priority 7 — Licence

- [ ] The custom "free use, no sale" licence is not open source and may discourage contributors. Decide whether to keep it or move to MIT/Apache-2.0. (Owner decision — do not change automatically.)

## 4. Suggested workflow for Cursor

1. Start with Priority 1 (macOS support). Verify with `./run.sh -w <test-folder>`, then in FULL mode run a harmless command like `ls`.
2. Do Priority 2 next so every later change is protected by tests.
3. Then Priorities 3 → 4 → 5, one commit each.
4. Only then start the `execution_loop.py` refactor (Priority 6).
5. Do not change permission or confirmation behaviour in a way that makes it **less** safe.

## 5. Notes

- Windows desktop is the original target; keep Windows working while adding macOS/Linux.
- Tests were not executed during the review (dependencies not installed in the review environment). Run `python -m unittest discover tests` first to get a baseline.
