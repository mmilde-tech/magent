# mAgent quick start (Windows)

Matches the repo **`run.bat`** / **`magent.cmd`** launcher and the Textual UI defaults.

**Default stack:** Qwen Coder via **llama-server** on **:8080**, optional **Qwen2.5-VL** on **:8081**. See [LLAMA_SERVER.md](LLAMA_SERVER.md).

**Easiest path:** [MAGENT_KIT.md](MAGENT_KIT.md) — `kit\setup-kit.ps1`, `bootstrap-llama.ps1`, drop GGUFs, **`install-cli.bat`** once, then **`magent`** from any project folder (no `setx`).

**Prefer a window app?** [mAgent Desktop](https://github.com/mmilde-tech/magent-desktop) uses this same core and llama setup — see [DESKTOP_EDITION.md](DESKTOP_EDITION.md).

## Run

From your **project folder** (recommended — that folder becomes the workspace):

```bat
cd C:\projects\my-site
magent
```

`magent.cmd` remembers **`MAGENT_START_DIR`** (where you launched), then starts mAgent from the install folder. You do **not** need to `cd` into the mAgent repo for daily work. One-time: **`install-cli.bat`** in the repo so `magent` is on PATH in new terminals.

`run.bat` creates `.venv`, installs `requirements.txt`, and installs Playwright Chromium once.

### Workspace vs install folder

| You run | Workspace (files the agent edits) |
|---------|-----------------------------------|
| `cd C:\projects\my-site` → `magent` | `C:\projects\my-site` |
| `cd C:\tools\magent` → `magent` | **The mAgent repo** (usually wrong for app fixes) |
| Anywhere → `magent -w C:\projects\my-site` | Path you pass |

Use **`/workspace`** or **`/status`** to confirm the active workspace.

### Reading another folder

Name a folder or file outside the workspace (for example `compare this with D:\projects\other-app`) and mAgent asks before reading it. **Allow** covers that folder and everything in it, or just that one file, until you quit mAgent. It can only read there: creating, editing, moving, and deleting stay inside the workspace. To work on the other project, use **`/workspace path`**. Details: [SHELL_SAFETY.md](SHELL_SAFETY.md#reading-outside-the-workspace).

### Textual vs classic UI

| Launcher | UI |
|----------|-----|
| `magent` or `run.bat` (default) | **Textual** — sidebar, timestamped activity log, `/verbose` previews |
| `magent --classic` | **Classic** — simpler Rich + prompt; shorter live model text |

Windows Terminal works well with the default Textual UI. There is no separate “Windows Terminal mode.”

## First launch

### A — mAgent Kit (recommended on Windows)

One-time: [MAGENT_KIT.md](MAGENT_KIT.md) — `magent-kit.json` beside the repo, models in `models\`, `install-cli.bat`, then **`magent`** from your project folder.

### B — Qwen Coder via llama-server (`setx` paths)

One-time: set `MAGENT_LLAMA_SERVER` and `MAGENT_LLAMA_MODEL` ([LLAMA_SERVER.md](LLAMA_SERVER.md)).  
Run `magent` from the project folder — mAgent starts llama on **:8080** automatically.

### C — Coder + screenshots (dual llama)

Add the vision model path (same guide, **Coder + vision** section):

```powershell
setx MAGENT_VISION_LLAMA_MODEL "E:\models\Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf"
```

Put **`mmproj-model-f16.gguf`** in the same folder. Open a **new** terminal, run `magent` — you should see **Coder model ready** and **Vision model ready**.

### D — LM Studio only (alternative)

1. Start **LM Studio** on `http://127.0.0.1:1234` and load a **tool-capable** coding model.
2. Do **not** set `MAGENT_LLAMA_SERVER` / `MAGENT_LLAMA_MODEL`.
3. Run `magent` from the project directory (or `magent -w "D:\path"`).

**Auto project analyze** is off by default — use `/project analyze` when you want a memory refresh.

## Keys (Textual UI)

| Action | Key |
|--------|-----|
| Quit | **Ctrl+Shift+Q** or `/exit` |
| Copy log (selection or all) | **Ctrl+C** on selection; **Ctrl+Shift+A** copy all |
| Follow latest log line | **End** / **Ctrl+End** in log (after scrolling up to read) |
| Attach clipboard image | **F2**, **Ctrl+Shift+V**, or `/attach` (Win+Shift+S → Copy first) |
| Toggle sidebar | **F3** |

`Ctrl+Q` is often captured by VS Code / Cursor — use **Ctrl+Shift+Q**.

Scrolling **up** in the log keeps your place; new lines only auto-scroll when you are already at the bottom.

## Screenshots (text-only coder)

Ways to attach an image (all use the **vision bridge** on :8081 when `MAGENT_VISION_LLAMA_MODEL` is set):

| Method | Example |
|--------|---------|
| Clipboard | Win+Shift+S → Copy, then **F2** or `/attach` |
| File path | `/attach C:\Users\me\Desktop\shot.png` |
| Path in the task | `"C:\Users\me\Desktop\Screenshot 2026-11-24 204831.png" describe the image` |

Use **double quotes** when the path contains spaces. Desktop/Downloads paths outside the project are OK (copied to `.local-agent/attachments/`).

### What mAgent does with your words

| You say | Activity line | Tools |
|---------|----------------|-------|
| **describe / read / explain** the image | Image Q&A — answer from vision summary | **None** — text reply only; does not scan the empty repo |
| **fix / update / match …** + screenshot | Screenshot bug reference | **edit_file**, etc. |

After Enter you should see `Loaded 1 image(s) from your message` when a path was detected, then `Describing image(s) with vision model…`.

Check **`/status`** for `Vision bridge: … @ http://127.0.0.1:8081`.

## Connect other apps (MCP)

Add a server once and its tools become available to the agent:

```text
/mcp add linear https://mcp.linear.app/mcp
/mcp login linear
/mcp
```

Local servers work too: `/mcp add memory -- npx -y @modelcontextprotocol/server-memory`. In Desktop use Settings → **MCP**. mAgent asks before each tool call, and servers defined by a project stay off until you approve them. All commands and config files: [MCP.md](MCP.md).

## After a turn

- **`/undo`** — revert all file changes from the **last** turn (backups stack).
- **`/rollback path`** — restore one file from mAgent's pre-edit backup (agent can also call **`restore_file`**).
- **`/settings`** — toggle gates and smoke; saved in `ui_settings.json` in the mAgent state folder (`%LOCALAPPDATA%\mAgent`) (includes **`stream_verbose`**).
- **`/verbose`** — toggles streaming detail (**on by default**); `/verbose off` for short previews only; persisted across restarts.
- **`/doctor`** — coder **online/offline**, workspace, **model trust**, verify.yaml, Playwright, contrast policy note.
- **`/model audit`** — local GGUF metadata + template scan; optional full SHA256 (`/model audit quick` = fast).
- **`/server`** — restart coder **:8080** without quitting mAgent (after long turns or **`/new`** when `/doctor` says offline). **`/server restart`** = force stop + start.
- **`/serverlog`** — coder llama log; **`/serverlog vision`** — VLM llama log.

### Internet: web search, git push/pull, installs

The **internet switch** decides what may go online, in Ask and Agent mode alike: **off** (private: nothing goes online, no cloud models), **ask** (default: mAgent shows each search, page, push or download and waits for you), **on** (searches and git fetch/pull run freely; pushes and installs still ask). Terminal: `/internet off|ask|on`; Desktop: the internet button in the header. The sites a search used appear as small icons. Details and limits: [PRIVACY.md](PRIVACY.md).

Ask mode is read-only, so pushes and installs need Agent mode. When you ask to push, pull or clone, Agent mode gets `git_fetch`, `git_pull` (fast-forward only), `git_clone` and `git_push`. A push always shows the remote, the branch and the commits first. mAgent never force-pushes.

Search backend, first that applies: `MAGENT_WEB_SEARCH_SEARXNG_URL` (your SearXNG) → `MAGENT_BRAVE_API_KEY` (Brave Search API) → the `ddgs` package (no key; in `requirements.txt`) → plain DuckDuckGo, which often answers automated requests with a bot check. If a search says *Web search unavailable*, set up one of the first three. With `ddgs`, engines are tried in order with a short timeout each: `MAGENT_WEB_SEARCH_DDGS_BACKENDS` (default `google,yahoo,bing,brave,mojeek,duckduckgo`; `auto` = ddgs' random pick), `MAGENT_WEB_SEARCH_DDGS_TIMEOUT` (default 6 s). Limits: `MAGENT_WEB_SEARCH_MAX_CALLS` (default 6 per answer), `MAGENT_WEB_FETCH_MAX_CHARS` (default 6000). `web_fetch` refuses localhost and private-network addresses; some sites (e.g. Wikipedia) refuse automated reading.

### Troubleshooting (common)

| Symptom | Fix |
|---------|-----|
| **Connection error** / streaming dies | **`/doctor`** → if offline, **`/server`** → wait for online → resend (not caused by **`/new`** alone). |
| Red **`run_terminal`** after **Allow** | Command ran but failed (PowerShell syntax, missing `grep`). See [SHELL_SAFETY.md](SHELL_SAFETY.md). |
| **EXFIL RISK** shell prompt | Command mixes network upload (curl, etc.) with secrets — deny unless you wrote it. See [SHELL_SAFETY.md](SHELL_SAFETY.md). |
| Unsure about downloaded GGUF | Prefer Qwen/unsloth/bartowski builds · **`/model audit`** · [TRUST_AND_VERIFICATION.md](TRUST_AND_VERIFICATION.md) |
| WEB gate: duplicate `<script src>` with CDN + local JS | Upgrade mAgent — old builds false-failed; gate compares real URLs now. |
| Thousands of `backups/` at magent repo root | Old default state dir; run `powershell -ExecutionPolicy Bypass -File scripts\clean_dev_state.ps1` once; new builds use `.local-agent/`. |
| **Reply hit the length limit** | One reply was longer than allowed. Finished lines of a new file are kept and the model continues. If it happens often, ask for smaller files or raise `MAGENT_LLM_MAX_TOKENS` (default 16384, see [LLAMA_SERVER.md](LLAMA_SERVER.md)). |
| **Path is outside workspace** | Reading there needs your Allow; changing files there is not possible. Use `/workspace path` to switch project. |
| MCP server **needs approval** / **needs sign-in** | `/mcp enable <name>` after reviewing it · `/mcp login <name>` · [MCP.md](MCP.md) |
| Page is blank when opened by double-click (console: **Cross-Origin Request Blocked** / **blocked by CORS policy**) | Browsers block local ES modules on `file://`; mAgent's smoke test serves over `http://`, so it passes anyway. Either paste the console error into mAgent (it runs `inline_scripts` and puts the scripts into `index.html`), or keep the files separate and serve the folder: `python -m http.server 8000` → http://localhost:8000. |
| Syntax/smoke pass but preview/UI wrong | Add [RUNTIME_VERIFY.md](RUNTIME_VERIFY.md) — `verify_runtime` or `runtime-verify.yaml` |
| Smoke “heading contrast” on gradient sites | Often a measurement limit — see **NOTE** lines in smoke; contrast FAIL on bad solids still applies |
| Status: **Context compacted** / model “forgot” an old step | Long session hit the context window — mAgent summarized older turns automatically. Use **`/clear`** between unrelated tasks; set `MAGENT_LLM_CONTEXT_COMPACT=0` to only mechanical trim |

### Static HTML: smoke vs behavioral verify

| Check | What it proves |
|-------|----------------|
| **`/smoke`**, `run_web_smoke` | Load, JS errors, DOM layout, theme toggle, contrast (with gradient/NOTE rules) — [PLAYWRIGHT_VERIFY.md](PLAYWRIGHT_VERIFY.md) |
| **`verify_runtime`** | Your steps: clicks, `assert_computed_style`, etc. — [RUNTIME_VERIFY.md](RUNTIME_VERIFY.md) |

Copy `docs/examples/runtime-verify.yaml.example` → `.local-agent/runtime-verify.yaml` in the **project** when you want turn-end behavioral gates.

### Harness, edits, and MCP (defaults)

| Topic | Default / where |
|-------|-----------------|
| **EDIT / EXPLORE** harness | On (`MAGENT_HARNESS_SIMPLE_MODES=1`); edit budget `MAGENT_MAX_HARNESS_EDIT_ITERATIONS` (26). Legacy per-mode caps when `=0`. |
| **Compact prompt** | `MAGENT_COMPACT_SYSTEM_PROMPT=1` — web skills load from `.local-agent/skills/` when relevant. |
| **`repo_map`** | Ranked symbols; auto on fix turns (`MAGENT_REPO_MAP_AUTO=1`). |
| **Fix ledger** | `report_issues` + ranked plan on repair tasks (`MAGENT_FIX_PLAN=1`). |
| **MCP** | On, but nothing runs until you add a server with `/mcp add` — [MCP.md](MCP.md). |
| **Longest reply** | `MAGENT_LLM_MAX_TOKENS` (16384); a smaller context window lowers it. |
| **Workspace profile** | Optional `.local-agent/magent.profile.yaml` (env `MAGENT_*` wins). |
| **Edit-repair checks** | Maintainers: `python scripts/run_edit_evals.py --plumbing-only`; `/edit-evals` in chat — [EDIT_EVAL_LIVE.md](EDIT_EVAL_LIVE.md). |

Setup walkthrough: [SETUP_GUIDE.html](../SETUP_GUIDE.html) (simple) · [MAGENT_KIT.md](MAGENT_KIT.md) · [LLAMA_SERVER.md](LLAMA_SERVER.md) · [DESKTOP_EDITION.md](DESKTOP_EDITION.md) · [STABILIZATION.md](dev/STABILIZATION.md).

**About:** mAgent was developed with substantial help from [Cursor AI](https://cursor.com) in the Cursor editor.