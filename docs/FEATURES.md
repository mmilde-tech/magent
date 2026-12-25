<!--
  Copyright (c) 2026 M.Milde <m.milde@gmail.com>
  mAgent — local coding agent
  SPDX-License-Identifier: Apache-2.0 — See LICENSE and NOTICE.
-->

# mAgent features (full list)

The [README](../README.md) gives the short version. This page lists everything in detail.

## Starting mAgent

**Workspace:** `magent` sets the workspace to the folder you launched from (`MAGENT_START_DIR`). Running `magent` from the **mAgent install folder** edits the agent repo — for your app, `cd` into that project first (e.g. `C:\projects\my-site`) or use `-w`.

| Flag | Effect |
|------|--------|
| *(default)* | **Textual** full-screen UI (best in Windows Terminal) |
| `--classic` | Rich inline UI + single prompt (less activity log) |
| `--tui` | Force Textual |
| `--no-analyze` | Skip auto project memory on startup |
| `--analyze` | Force re-scan project memory |
| `--resume ID` | Restore session |

**Windows details:** [docs/QUICKSTART.md](QUICKSTART.md) (`magent.cmd`, `run.bat`, Ctrl+Shift+Q quit).

## What mAgent can do

- **Textual UI** — sidebar, status bar + chat log (`Ctrl+Shift+A` copy all, drag-select + `Ctrl+C`); log **does not yank scroll** when you read older lines — scroll to bottom or **End** to follow live output; `Ctrl+Shift+Q` quit
- **PLAN / ASK / ACT** — `/plan` outline without tools; `/ask` read-only exploration; `/act` edit and run full tools
- **Dual llama auto-start** — coder **:8080**; the optional VLM **:8081** loads only for an attached image and unloads after; one `magent` launch from your project folder
- **Screenshots / vision bridge** — `Ctrl+Shift+V`, **F2**, `/attach`, or **paste a quoted image path** in the task (`"C:\...\shot.png" describe the image`). VLM on :8081 summarizes once; Qwen Coder gets text. **Describe / read image** = answer only (no `project_tree` or shell). **Fix / build from screenshot** = vision summary + edit tools
- **Model control** — `/model`, `/model sync` (llama alias or LM Studio load)
- **Package install prompts** — explicit Allow/Deny before `pip` / `npm` / etc.
- **MCP servers** — connect other apps (local or remote, browser sign-in) with `/mcp` or Desktop Settings → MCP; see [docs/MCP.md](MCP.md)
- **Reading outside the project** — point mAgent at another folder or file and it asks first; approval covers that folder tree (or that one file) until you quit. Changes stay inside the workspace — [docs/SHELL_SAFETY.md](SHELL_SAFETY.md#reading-outside-the-workspace)
- **Long files survive the reply limit** — a new file cut off mid-write keeps its finished lines and the model continues from there; an existing file is never replaced by a partial reply
- **Workspace profile** — `.local-agent/magent.profile.yaml` for MCP, repo_map, gates (env `MAGENT_*` wins)
- **Harness Phase 3** — default **EDIT / EXPLORE** step budgets (`MAGENT_HARNESS_SIMPLE_MODES`); compact system prompt (`MAGENT_COMPACT_SYSTEM_PROMPT`); legacy per-mode caps when `MAGENT_HARNESS_SIMPLE_MODES=0`
- **Project memory** — scans manifests/README into `<workspace>/.local-agent/project_memory/`
- **Permissions** (`/permissions`): read-only → edit → full (shell needs **full**)
- **`/settings`** — list/toggle trust gates and smoke options (saved in `.local-agent/ui_settings.json`; no sidebar clutter)
- **Syntax gate (Phase A)** + **validators (Phase B)** — universal lint, py/js/css/html, React TS via `tsc`/esbuild; `/status` shows toolchain. See [docs/TRUST_AND_VERIFICATION.md](TRUST_AND_VERIFICATION.md) for Phases C–E.
- **Edit diffs** — after `write_file` / `edit_file` / `apply_patch`, colored unified diff in chat (`path +N -M`); `/diff path` anytime
- **`apply_patch`** — unified-diff hunks with **fuzzy locate** (wrong `@@` lines, blank context, tab/space); gate nudges to `read_file` + `edit_file` when context fails; **`outline_file`** for quick HTML/CSS/JS structure; **`repo_map`** ranked workspace symbols (auto on every edit turn; `MAGENT_REPO_MAP_*`); project rules from `.local-agent/rules.md` or `AGENTS.md`
- **Browser smoke** — Playwright in the mAgent venv (`run_web_smoke`, `/smoke`); contrast on gradients uses conservative rules (no false “white on white” on gradient headers); unmeasurable backgrounds show **NOTE — not measured**, not FAIL — [docs/PLAYWRIGHT_VERIFY.md](PLAYWRIGHT_VERIFY.md)
- **Runtime verify** — `verify_runtime` / auto-generated `.local-agent/runtime-verify.yaml` on web-repair turns (preview + sliders); gate blocks “done” when behavior fails — [docs/RUNTIME_VERIFY.md](RUNTIME_VERIFY.md)
- **`/verbose`** — toggles fuller model streaming text in the activity log (**on by default**; saved in `/settings` → `stream_verbose`; `MAGENT_STREAM_VERBOSE=0` for compact)
- **ESLint in syntax gate** — when the repo has eslint config, touched `.js`/`.ts` files are linted at gate time (`MAGENT_ESLINT_GATE=0` to disable)
- **Edit preview** — optional `MAGENT_EDIT_PREVIEW=1`: unified diff + Apply/Reject before each write/edit/patch
- **Trust gates** — blocks “done” when syntax still fails, when the model claims a fix without a tool write, or when named files are still invalid on disk (`magent/core/turn_integrity.py`)
- **Context trim** — shrinks old tool output; **auto LLM compaction** when near limit (summarize old turns, keep recent steps); `/clear` for a hard reset; `MAGENT_LLM_CONTEXT_COMPACT=0` to disable
- **Backups log** — file backups + `backups/…/changes.jsonl` so `/history` works after restart; **`/undo`** reverts the last turn
- **Privacy** — coder/VLM default to **127.0.0.1**; no outbound prompt upload for normal use. Remote MCP servers are the exception you add yourself: they receive what their tools are called with
- **Model trust** — GGUF metadata + chat-template heuristics + optional SHA256 catalog; **`/model audit`**, **`/doctor`** — [docs/TRUST_AND_VERIFICATION.md](TRUST_AND_VERIFICATION.md) (Model trust)
- **FULL shell** — confirm each new command (allow once → skip repeats this session); **exfil guard** blocks/warns on curl+wget+secrets patterns; Windows uses **PowerShell** (`&&` rewritten on PS 5; **Allow** ≠ command success). See [docs/SHELL_SAFETY.md](SHELL_SAFETY.md)
- **AUTONOMOUS** (`/permissions autonomous`, Desktop: *Autonomous* with a ⚠ badge) — for unattended runs: no Allow/Deny prompts. Workspace edits, deletes, shell, local installs and tests are auto-allowed; `.env`/`.git`/MCP config, paths outside the workspace, `git push`/`reset --hard`, `sudo`, global installs, exfil patterns and unapproved MCP tools are auto-refused (the model gets an error and continues). Never restored on resume; `/permissions` cycling skips it. Policy: `magent/security/autonomous.py`
- **Protected paths** — the file tools refuse to read `.env` files, inside or outside the workspace, and refuse to change `.env`, `.git`, or the project's MCP and verify files
- **Mid-session llama recovery** — **`/server`** / **`/server restart`** when coder **:8080** dies; one automatic recover on connection errors; **`/new`** clears chat only — see [docs/LLAMA_SERVER.md](LLAMA_SERVER.md)
- **Runtime data** — mAgent's own state in **`%LOCALAPPDATA%\mAgent`** on Windows / `~/.local/state/magent` on Linux (sessions, backups, logs, llama logs; portable kit: `<install>/.local-agent/`); workspace still uses **`<project>/.local-agent/`** for project memory — `scripts/clean_dev_state.ps1` for legacy clutter at repo root

Sessions, backups, git tools — type `/help` in the app.

## Sessions, save, and restart

Session files live in **`sessions/<id>.json`** inside the mAgent state folder (`%LOCALAPPDATA%\mAgent` on Windows; not your project). Override with `MAGENT_STATE_DIR`. They store the **model conversation** (messages, tools), workspace path, model, and permission. File-edit backups and audit logs are under the same state dir (not your project tree).

**When it saves:** after each **finished** agent turn, and when you **`/exit`** or **`Ctrl+Q`**. There is no `/save` command — quit cleanly if you want the latest chat on disk.

**After restart:** a plain `run.bat -w "…"` starts a **new** session. To continue the old chat with the model:

```powershell
.\run.bat -w "C:\path\to\project" --resume YOUR_SESSION_ID
```

Or run mAgent and use **`/resume YOUR_SESSION_ID`** (id from **`/sessions`** or the sidebar).

| After resume | |
|--------------|---|
| **Yes** | Model context (prior messages), workspace/model/permission, **file edits on disk** in your project |
| **No** | On-screen chat log replay, a **stuck mid-turn** (not saved until the turn ends), in-window **`/history`** list (new process), PLAN mode / pending images |

Use **`/diff path`** after resume before more destructive edits. One active agent per workspace is safest.

## Running mAgent from VS Code / Cursor

**Contributing to mAgent:** start with [AGENTS.md](../AGENTS.md) and the full architecture reference [docs/CLAUDE_CODE_DEVELOPER.md](CLAUDE_CODE_DEVELOPER.md).

Open the **mAgent** repo as the workspace (so `magent/main.py` and `.venv` resolve). **Terminal → Run Task…** and pick e.g. **mAgent: Classic UI (IDE terminal)** or **mAgent: Textual UI** — you’ll be prompted for the project path (`-w`); default is the opened folder.

Tasks live in [`.vscode/tasks.json`](../.vscode/tasks.json). With llama setup, mAgent starts the model; with LM Studio-only setup, start LM Studio first.
