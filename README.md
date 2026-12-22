<!--
  Copyright (c) 2026 M.Milde <m.milde@gmail.com>
  mAgent — local coding agent
  SPDX-License-Identifier: Apache-2.0 — See LICENSE and NOTICE.
-->

<p align="center">
  <img src="magent.png" alt="mAgent — local coding agent (llama-server + optional VLM)" width="320">
</p>

# mAgent

**Public preview 0.2.0** · 24 December 2026 · Created and developed by **M.Milde** · [Apache-2.0](#license) · [Roadmap](docs/ROADMAP.md)

Fully local coding agent: **Qwen Coder on llama-server → tools → your project files**. **Privacy and security first:** prompts and edits stay on **loopback** (`127.0.0.1`); no cloud API for the agent loop; GGUF trust checks, protected `.env`, shell confirmations, and an **exfil guard** on risky `run_terminal` commands. The one exception is **opt-in**: web search in **Ask** mode (globe switch in Desktop, `web_search_ask` in `/settings`) sends search queries and page requests to the web — Agent mode never searches.

## Status: public preview

mAgent 0.2.0 is a **preview**. What it is today, and what comes next:

| Today (0.2.0) | Coming next ([roadmap](docs/ROADMAP.md)) |
|---------------|-------------------------------------------|
| **Windows** (PowerShell / Windows Terminal) | macOS; Linux install scripts (the test suite already runs on Linux in CI) |
| Local models via **llama-server** (auto-started) or **LM Studio** | **Ollama**, any OpenAI-compatible endpoint, and **Claude** (Anthropic API) as an opt-in cloud provider |
| Install from a git clone (or the portable Kit) | `pip install magent-agent` / `pipx` |
| Defaults tuned by hand (`MAGENT_LLAMA_ARGS`, `MAGENT_POWER_PROFILE`) | Automatic tuning for your GPU / RAM and model size |
| Interactive UI (Textual, classic, Desktop) | Non-interactive `magent run "task"` for scripts and CI |

Bug reports and model-compatibility reports are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

GGUF models are **not part of this repo** — download once (LM Studio, Hugging Face, etc.) and point mAgent at the paths. Prefer **official coder builds** (Qwen, unsloth, bartowski, lmstudio-community); run **`/model audit`** after download.

## Easiest install — mAgent Kit (Windows)

Portable folder: **`magent-kit.json`** + relative paths — no `setx`. Scripts download **llama-server** and pick models from `models\coder\` and `models\vision\`.

```powershell
cd C:\tools\magent-kit\magent
.\kit\setup-kit.ps1
.\kit\bootstrap-llama.ps1
.\install-cli.bat
# copy Qwen Coder + Qwen2.5-VL GGUFs into ..\models\...
```

Open a **new** terminal in your **project folder** and run **`magent`** — that directory is the workspace. Full guide: [docs/MAGENT_KIT.md](docs/MAGENT_KIT.md).

## Prerequisites

1. **Python 3.11+**
2. **llama.cpp `llama-server`** + **Qwen3 Coder** (or similar) GGUF — mAgent auto-starts the coder on **:8080** — see [docs/LLAMA_SERVER.md](docs/LLAMA_SERVER.md)
3. Optional **screenshots:** **Qwen2.5-VL** GGUF + `mmproj` — second llama-server on **:8081** via `MAGENT_VISION_LLAMA_MODEL`

**Alternative:** run a tool-capable model in [LM Studio](https://lmstudio.ai/) on `http://127.0.0.1:1234` (do **not** set `MAGENT_LLAMA_SERVER` / `MAGENT_LLAMA_MODEL`).

**Setup guide (HTML):** open [`SETUP_GUIDE.html`](SETUP_GUIDE.html) — short install path; embedded docs include **MAGENT_KIT**, **MCP**, **EDIT_EVAL_LIVE**, trust gates, and more. Regenerate: `python scripts/embed_setup_guide_docs.py`.

**mAgent Desktop (window app):** separate repo [mmilde-tech/magent-desktop](https://github.com/mmilde-tech/magent-desktop) — same core via `MAGENT_CORE_PATH`, install via `mAgent-Desktop-Setup-*.exe`. Overview: [docs/DESKTOP_EDITION.md](docs/DESKTOP_EDITION.md) · Desktop guide: [magent-desktop SETUP_GUIDE.html](https://github.com/mmilde-tech/magent-desktop/blob/main/SETUP_GUIDE.html).

## Quick start

Use a **path without spaces** (e.g. `C:\tools\magent`).

```powershell
git clone https://github.com/mmilde-tech/magent.git
cd magent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# One-time: MAGENT_LLAMA_SERVER + MAGENT_LLAMA_MODEL (see LLAMA_SERVER.md)
.\install-cli.bat
```

Open a **new** terminal in your **project folder**:

```powershell
cd C:\projects\my-site
magent
```

Or: `magent -w "C:\path\to\your\project"`.

**Workspace:** `magent` sets the workspace to the folder you launched from (`MAGENT_START_DIR`). Running `magent` from the **mAgent install folder** edits the agent repo — for your app, `cd` into that project first (e.g. `C:\projects\my-site`) or use `-w`.

| Flag | Effect |
|------|--------|
| *(default)* | **Textual** full-screen UI (best in Windows Terminal) |
| `--classic` | Rich inline UI + single prompt (less activity log) |
| `--tui` | Force Textual |
| `--no-analyze` | Skip auto project memory on startup |
| `--analyze` | Force re-scan project memory |
| `--resume ID` | Restore session |

**Windows details:** [docs/QUICKSTART.md](docs/QUICKSTART.md) (`magent.cmd`, `run.bat`, Ctrl+Shift+Q quit).

## Features

- **Textual UI** — sidebar, status bar + chat log (`Ctrl+Shift+A` copy all, drag-select + `Ctrl+C`); log **does not yank scroll** when you read older lines — scroll to bottom or **End** to follow live output; `Ctrl+Shift+Q` quit
- **PLAN / ASK / ACT** — `/plan` outline without tools; `/ask` read-only exploration; `/act` edit and run full tools
- **Dual llama auto-start** — coder **:8080**; the optional VLM **:8081** loads only for an attached image and unloads after; one `magent` launch from your project folder
- **Screenshots / vision bridge** — `Ctrl+Shift+V`, **F2**, `/attach`, or **paste a quoted image path** in the task (`"C:\...\shot.png" describe the image`). VLM on :8081 summarizes once; Qwen Coder gets text. **Describe / read image** = answer only (no `project_tree` or shell). **Fix / build from screenshot** = vision summary + edit tools
- **Model control** — `/model`, `/model sync` (llama alias or LM Studio load)
- **Package install prompts** — explicit Allow/Deny before `pip` / `npm` / etc.
- **MCP servers** — connect other apps (local or remote, browser sign-in) with `/mcp` or Desktop Settings → MCP; see [docs/MCP.md](docs/MCP.md)
- **Reading outside the project** — point mAgent at another folder or file and it asks first; approval covers that folder tree (or that one file) until you quit. Changes stay inside the workspace — [docs/SHELL_SAFETY.md](docs/SHELL_SAFETY.md#reading-outside-the-workspace)
- **Long files survive the reply limit** — a new file cut off mid-write keeps its finished lines and the model continues from there; an existing file is never replaced by a partial reply
- **Workspace profile** — `.local-agent/magent.profile.yaml` for MCP, repo_map, gates (env `MAGENT_*` wins)
- **Harness Phase 3** — default **EDIT / EXPLORE** step budgets (`MAGENT_HARNESS_SIMPLE_MODES`); compact system prompt (`MAGENT_COMPACT_SYSTEM_PROMPT`); legacy per-mode caps when `MAGENT_HARNESS_SIMPLE_MODES=0`
- **Project memory** — scans manifests/README into `<workspace>/.local-agent/project_memory/`
- **Permissions** (`/permissions`): read-only → edit → full (shell needs **full**)
- **`/settings`** — list/toggle trust gates and smoke options (saved in `.local-agent/ui_settings.json`; no sidebar clutter)
- **Syntax gate (Phase A)** + **validators (Phase B)** — universal lint, py/js/css/html, React TS via `tsc`/esbuild; `/status` shows toolchain. See [docs/TRUST_AND_VERIFICATION.md](docs/TRUST_AND_VERIFICATION.md) for Phases C–E.
- **Edit diffs** — after `write_file` / `edit_file` / `apply_patch`, colored unified diff in chat (`path +N -M`); `/diff path` anytime
- **`apply_patch`** — unified-diff hunks with **fuzzy locate** (wrong `@@` lines, blank context, tab/space); gate nudges to `read_file` + `edit_file` when context fails; **`outline_file`** for quick HTML/CSS/JS structure; **`repo_map`** ranked workspace symbols (auto on every edit turn; `MAGENT_REPO_MAP_*`); project rules from `.local-agent/rules.md` or `AGENTS.md`
- **Browser smoke** — Playwright in the mAgent venv (`run_web_smoke`, `/smoke`); contrast on gradients uses conservative rules (no false “white on white” on gradient headers); unmeasurable backgrounds show **NOTE — not measured**, not FAIL — [docs/PLAYWRIGHT_VERIFY.md](docs/PLAYWRIGHT_VERIFY.md)
- **Runtime verify** — `verify_runtime` / auto-generated `.local-agent/runtime-verify.yaml` on web-repair turns (preview + sliders); gate blocks “done” when behavior fails — [docs/RUNTIME_VERIFY.md](docs/RUNTIME_VERIFY.md)
- **`/verbose`** — toggles fuller model streaming text in the activity log (**on by default**; saved in `/settings` → `stream_verbose`; `MAGENT_STREAM_VERBOSE=0` for compact)
- **ESLint in syntax gate** — when the repo has eslint config, touched `.js`/`.ts` files are linted at gate time (`MAGENT_ESLINT_GATE=0` to disable)
- **Edit preview** — optional `MAGENT_EDIT_PREVIEW=1`: unified diff + Apply/Reject before each write/edit/patch
- **Trust gates** — blocks “done” when syntax still fails, when the model claims a fix without a tool write, or when named files are still invalid on disk (`core/turn_integrity.py`)
- **Context trim** — shrinks old tool output; **auto LLM compaction** when near limit (summarize old turns, keep recent steps); `/clear` for a hard reset; `MAGENT_LLM_CONTEXT_COMPACT=0` to disable
- **Backups log** — file backups + `backups/…/changes.jsonl` so `/history` works after restart; **`/undo`** reverts the last turn
- **Privacy** — coder/VLM default to **127.0.0.1**; no outbound prompt upload for normal use. Remote MCP servers are the exception you add yourself: they receive what their tools are called with
- **Model trust** — GGUF metadata + chat-template heuristics + optional SHA256 catalog; **`/model audit`**, **`/doctor`** — [docs/TRUST_AND_VERIFICATION.md](docs/TRUST_AND_VERIFICATION.md) (Model trust)
- **FULL shell** — confirm each new command (allow once → skip repeats this session); **exfil guard** blocks/warns on curl+wget+secrets patterns; Windows uses **PowerShell** (`&&` rewritten on PS 5; **Allow** ≠ command success). See [docs/SHELL_SAFETY.md](docs/SHELL_SAFETY.md)
- **AUTONOMOUS** (`/permissions autonomous`, Desktop: *Autonomous* with a ⚠ badge) — for unattended runs: no Allow/Deny prompts. Workspace edits, deletes, shell, local installs and tests are auto-allowed; `.env`/`.git`/MCP config, paths outside the workspace, `git push`/`reset --hard`, `sudo`, global installs, exfil patterns and unapproved MCP tools are auto-refused (the model gets an error and continues). Never restored on resume; `/permissions` cycling skips it. Policy: `security/autonomous.py`
- **Protected paths** — the file tools refuse to read `.env` files, inside or outside the workspace, and refuse to change `.env`, `.git`, or the project's MCP and verify files
- **Mid-session llama recovery** — **`/server`** / **`/server restart`** when coder **:8080** dies; one automatic recover on connection errors; **`/new`** clears chat only — see [docs/LLAMA_SERVER.md](docs/LLAMA_SERVER.md)
- **Runtime data** — mAgent install state under **`magent/.local-agent/`** (sessions, backups, logs, llama logs); workspace still uses **`<project>/.local-agent/`** for project memory — `scripts/clean_dev_state.ps1` for legacy clutter at repo root

Sessions, backups, git tools — type `/help` in the app.

## Sessions, save, and restart

Session files live in **`magent/.local-agent/sessions/<id>.json`** (mAgent install, not your project). Override with `MAGENT_STATE_DIR`. They store the **model conversation** (messages, tools), workspace path, model, and permission. File-edit backups and audit logs are under the same state dir (not your project tree).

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

## VS Code / Cursor / Claude Code

**Contributing to mAgent:** start with [AGENTS.md](AGENTS.md) and the full architecture reference [docs/CLAUDE_CODE_DEVELOPER.md](docs/CLAUDE_CODE_DEVELOPER.md).

Open the **mAgent** repo as the workspace (so `main.py` and `.venv` resolve). **Terminal → Run Task…** and pick e.g. **mAgent: Classic UI (IDE terminal)** or **mAgent: Textual UI** — you’ll be prompted for the project path (`-w`); default is the opened folder.

Tasks live in [`.vscode/tasks.json`](.vscode/tasks.json). With llama setup, mAgent starts the model; with LM Studio-only setup, start LM Studio first.

## Configuration (`config.py`)

| Variable | Default | Purpose |
|----------|---------|---------|
| `SYNTAX_GATE_ENABLED` | `True` | Require `validate_syntax` pass on edited files before turn ends |
| `SYNTAX_GATE_MAX_RETRIES` | `4` | Auto-nudges when syntax gate fails |
| `SYNTAX_GATE_STRICT_UNKNOWN` | `False` | Treat `valid: null` (missing Node/tsc) as blocking |
| `SHOW_EDIT_DIFF_ON_SAVE` | `True` | Show colored diff after saves |
| `MAX_EDIT_DIFF_LINES` | `100` | Truncate large diffs in chat |
| `WORK_CLAIM_GATE_ENABLED` | `True` | Block chat-only “fixed” without `edit_file`/`write_file` |
| `TARGET_FILE_GATE_ENABLED` | `True` | Block while paths in the task still fail syntax on disk |
| `MAX_WORK_CLAIM_RETRIES` | `4` | Retries for work-claim / target-file gates |
| `SHELL_CONFIRM_EVERY` | `True` | Prompt before each `run_terminal` in FULL (session allowlist on Allow) |
| `SHELL_EXFIL_GUARD` | `True` | Block/warn shell commands that may upload secrets (`MAGENT_SHELL_EXFIL_GUARD=0` to disable) |
| `MODEL_TRUST_ENABLED` | `True` | Local GGUF audit on startup/doctor (`MAGENT_MODEL_TRUST=0` to disable) |
| `CONTEXT_LIMIT_CHARS` | `120000` | Chat history cap before trim (tool blobs shrunk first) |
| `CONTEXT_LIMIT_TOKENS` | `None` | Optional fixed token cap (overrides server context sizing) |
| `SYSTEM_PROMPT_WEB_RULES` | `True` | Extra HTML/smoke rules only if workspace has `index.html` |

**Environment (primary):** `MAGENT_LLAMA_SERVER` + `MAGENT_LLAMA_MODEL` (coder), `MAGENT_VISION_LLAMA_MODEL` (+ optional `MAGENT_VISION_MMPROJ`, `MAGENT_VISION_LLAMA_ARGS`), `MAGENT_LLAMA_ARGS`, `MAGENT_LLM_MAX_TOKENS` (longest single reply, default `16384`), `MAGENT_MAX_AGENT_ITERATIONS`, `MAGENT_POWER_PROFILE`, `MAGENT_CONTEXT_LIMIT_*`, `MAGENT_SHELL_CONFIRM_EVERY=0`, optional `MAGENT_STATE_DIR` (default `magent/.local-agent`). **Security:** `MAGENT_MODEL_TRUST`, `MAGENT_MODEL_TRUST_HASH`, `MAGENT_SHELL_EXFIL_GUARD`. **MCP:** `MAGENT_MCP`, `MAGENT_MCP_CONFIRM`, `MAGENT_MCP_MAX_TOOLS` ([docs/MCP.md](docs/MCP.md)). **UI:** `MAGENT_STREAM_VERBOSE=1`, `MAGENT_LIVE_PREVIEW_MAX_CHARS`, `MAGENT_STREAM_PREVIEW_LOG_MAX_CHARS`. **Gates:** `MAGENT_RUNTIME_VERIFY_GATE`, `MAGENT_RUNTIME_VERIFY_SKIP_UNAVAILABLE`, `MAGENT_MAX_EDIT_LINES_PER_FILE_PER_TURN` (default `120`, `0` off — caps line churn per file per turn). **Context:** `MAGENT_TOOL_SCHEMA_COMPACT` (default on), `MAGENT_TOOL_SCHEMA_MAX_DESC` (~120), `MAGENT_TOOL_SCHEMA_TOKEN_BUDGET_WARN` (doctor-style budget ~2000 est. tokens); estimate: `python scripts/prompt_token_estimate.py`.

**Environment (LM Studio fallback):** `MAGENT_LM_STUDIO_HOST`, `MAGENT_LM_STUDIO_API_KEY` — used when llama env is not set.

**Tools:** `read_file` accepts `start_line`, `end_line`, `line_numbers` for large files.

**Figma Desktop (opencode-figma):** set `MAGENT_FIGMA_ROOT` to your [opencode-figma](https://github.com/mmilde-tech/opencode-figma) clone, run `npm install` there, open Figma Desktop with a file. mAgent exposes the same `figma_*` tools as the OpenCode plugin (local CDP, no shell confirm). `/status` shows on/off. `MAGENT_FIGMA_TOOLS=0` disables. Load skill **figma-desktop** for workflow. Optional setup helpers: [`integrations/figma/`](integrations/figma/).

## Contributing & CI

**Use a project venv** (recommended). `run.bat` creates `.venv` on first launch and installs `requirements.txt` + Playwright Chromium there — day-to-day runs should not rely on a global `pip install`.

**Local checks** (same as [GitHub Actions](.github/workflows/test.yml)):

```powershell
cd magent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

If you already use `run.bat`, activate the same env first: `.\.venv\Scripts\Activate.ps1`, then run the tests above. Python **3.11+**. Runtime deps: `requirements.txt`; `pyproject.toml` is metadata only. Optional: `requirements-dev.txt` (pytest).

**CI:** On push/PR to `main`/`master`, Actions installs `requirements.txt`, runs `ruff` and the test suite on Ubuntu and Windows (no live llama/LM Studio, no live browser smoke).

Pull requests should keep tests green; add or update tests under `tests/` when behavior changes. Full guide: [CONTRIBUTING.md](CONTRIBUTING.md) · Security reports: [SECURITY.md](SECURITY.md) · Changes: [CHANGELOG.md](CHANGELOG.md).

See [docs/TRUST_AND_VERIFICATION.md](docs/TRUST_AND_VERIFICATION.md) for behavior and future phases (C–E).

## Layout

```
main.py                 # Entry
interface/textual_app.py
core/execution_loop.py    # Agent + local LLM + trust gates
core/llama_server.py      # Auto-start coder :8080 + VLM :8081
core/turn_integrity.py    # Work-claim / target-file gates
tools/                    # Filesystem, git, shell, verification
tools/validator_capabilities.py  # Node/tsc/esbuild probe
security/                 # Workspace guard, model trust, shell exfil guard, confirms
memory/                   # Sessions + project memory
docs/TRUST_AND_VERIFICATION.md  # Trust roadmap (Phases A–E)
docs/ROADMAP.md                 # Feature tiers + what's done / next
docs/dev/                       # Maintainer plans (1.0 launch plan, stabilization, improvement plans)
docs/RELIABLE_STATIC_WEB.md     # Static HTML/CSS/JS on small GPU
docs/RUNTIME_VERIFY.md          # Behavioral Playwright checks (preview/DOM)
docs/PLAYWRIGHT_VERIFY.md       # Built-in web smoke + contrast policy
docs/LLAMA_SERVER.md            # Primary setup: llama + optional dual VLM
docs/SHELL_SAFETY.md            # FULL shell, Allow vs exit code, reads outside the workspace
docs/MCP.md                     # MCP servers: add, sign in, approve, config files
docs/MAGENT_KIT.md              # Portable kit layout + bootstrap scripts
kit/                            # setup-kit.ps1, bootstrap-llama.ps1, Launch-Magent.cmd
```

## License

mAgent is licensed under the **[Apache License 2.0](LICENSE)**.

**mAgent is created and developed by M.Milde.** If you redistribute mAgent or a work based on it, the Apache License requires you to keep the [NOTICE](NOTICE) file (or its text in your documentation or About screen), which carries this credit and a link to the official repository.

The name **mAgent** and the logo are not covered by the licence: a modified version may say it is *based on mAgent by M.Milde*, but must not present itself as the official mAgent.

## Acknowledgements

mAgent is genuinely built with help from friends and agents like [Cursor](https://cursor.com) and [Claude](https://claude.com).
