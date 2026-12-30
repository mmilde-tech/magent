# mAgent — developer reference (Claude Code)

**Last oriented:** December 2026 · **Branch:** `main` on [mmilde-tech/magent](https://github.com/mmilde-tech/magent)

This document describes **how mAgent is built today**: runtime architecture, modules, tools, trust gates, configuration, evals, and Desktop integration. Use it as the single source of truth when continuing development with Claude Code or any other agent.

**Entry point for agents:** [AGENTS.md](../AGENTS.md) in the repo root.

---

## 1. What mAgent is

mAgent is a **fully local coding agent**:

- **LLM:** Qwen-class coder on **llama-server** (`127.0.0.1:8080`) or optional **LM Studio** (`:1234`).
- **Loop:** OpenAI-compatible chat + **function tools** → read/search/edit files → **trust gates** before “done”.
- **UI:** Textual full-screen (default), classic Rich UI (`--classic`), or **mAgent Desktop** (separate repo, same core).
- **Privacy:** No cloud API in the default loop; prompts and edits stay on loopback unless the user runs outbound shell commands.

**Positioning:** prove **disk changes** and project checks — not a full IDE clone. See [ROADMAP.md](ROADMAP.md).

---

## 2. Repository layout

```text
<repo>/
  magent/                   # The installable package (PyPI: magent-agent; command: magent)
    __about__.py            # Single version source (+ __api_version__ for Desktop)
    cli.py, __main__.py     # `magent` / `python -m magent` → main.py
    main.py                 # CLI entry → bootstrap → Textual or classic loop
    config.py               # Env-backed settings (large; search MAGENT_* here)
    paths.py                # Per-user state dir, kit mode, one-time state copy
    _legacy_imports.py      # Deprecated `core`/`config` … aliases (Desktop bridge; removed in 1.1)
    core/                   # Agent brain: loop, gates, LLM, intent, harness
    tools/                  # Tool implementations (filesystem, smoke, git, …)
    interface/              # UI: Textual, terminal, slash commands, bridge contract
    memory/                 # Sessions, project memory, global memory
    security/               # Permissions, backups, protected paths, shell confirm
    platform/               # The ONLY place with OS checks: processes, ports, shells, user env, clipboard
    evals/                  # Intent JSON fixtures, edit-repair fixtures, registry
    starter-skills/         # Bundled skill markdown (copied to workspace on use)
    grammars/, bridge/      # Package data: tool-call grammar, Figma bridge script
  scripts/                  # run_edit_evals.py, check_test_env.py, embed docs, dev/rewrite_imports.py …
  tests/                    # unittest suite (primary CI style)
  docs/                   # Human + agent documentation (maintainer plans in docs/dev/)
  integrations/figma/     # Optional Figma Desktop setup helpers
```

**OS-specific code** goes in `magent/platform/` only (`process.py` kill trees / port listeners / job objects,
`shell.py` PowerShell vs zsh/bash + arg splitting, `env.py` Windows user env, `binaries.py` `.exe`/`.cmd` names,
`desktop.py` clipboard / open). Elsewhere call `magent.platform.is_windows()` etc.; `tests/test_platform_guard.py`
fails on `sys.platform`, `os.name`, `taskkill`, `winreg`, `CREATE_NO_WINDOW` … outside that package. Tests patch
one point: `magent.platform.system` (`"windows"` / `"macos"` / `"linux"`).

**Install & setup:** `install.ps1` / `install.sh` (venv + `magent` command) → `magent setup`
(`magent/core/setup_wizard.py`: hardware probe `magent/platform/hardware.py`, llama.cpp build choice/download
`magent/core/llama_install.py`, model choice/download `magent/core/model_recommend.py`, all via
`magent/core/downloads.py` with SHA-256 checks) → writes `config.toml` (`magent/core/user_config.py`, applied in
`config.py` right after the kit; env/setx win). `magent doctor` = `magent/core/doctor.py`. Subcommands are
dispatched in `magent/cli.py` before the agent starts.

**Not in git:** per-machine state in the mAgent state folder (`%LOCALAPPDATA%\mAgent` on Windows, `~/.local/state/magent` on Linux, `~/Library/Application Support/mAgent` on macOS; `<install>/.local-agent` in kit mode) and `<workspace>/.local-agent/` (mostly gitignored).

---

## 3. Runtime architecture

```mermaid
flowchart TB
  subgraph entry [Entry]
    MAIN[magent/main.py]
    BOOT[magent/core/startup.bootstrap]
  end
  subgraph session [Session]
    SESS[AgentSession]
    SETUP[magent/core/turn_setup.setup_turn]
    LOOP[execution_loop.run_turn]
  end
  subgraph model [Model]
    LLM[magent/core/llm_chat.complete_chat]
    LS[llama-server :8080]
    LM[LM Studio optional]
  end
  subgraph tools [Tools]
    REG[magent/core/tool_registry.execute_tool]
    FS[magent/tools/filesystem.py]
    VER[magent/tools/verification.py]
    SM[magent/tools/builtin_web_smoke.py]
  end
  subgraph gates [Trust]
    END[magent/core/turn_end_gates]
    TG[magent/core/turn_gates]
  end
  MAIN --> BOOT --> SESS
  SESS --> SETUP --> LOOP
  LOOP --> LLM
  LLM --> LS
  LLM --> LM
  LOOP --> REG
  REG --> FS
  REG --> VER
  REG --> SM
  LOOP --> END --> TG
```

### One user message (ACT turn)

1. **`AgentSession.run_turn(user_text)`** (`magent/core/execution_loop.py`).
2. **`setup_turn`** builds user message: images, harness suffixes, web-repair hints, file scope, skills (`magent/core/turn_setup.py`).
3. **`compute_turn_mode_state` / `build_turn_mode_report`** — primary mode, step budget, smoke eligibility (`magent/core/turn_mode.py`).
4. **Tool schemas** filtered by tier, permission, static-web profile (`magent/core/tool_tiers.py`, `magent/core/tool_registry.py`).
5. **Loop:** `complete_chat` → parse/heal tool calls → `execute_tool` → append tool results → trim context.
6. **Mid-turn:** syntax autofix on edits, repair hints, identical-call loop stop, step-budget extensions on progress (`magent/core/harness_progress.py`).
7. **When model stops with text (no tools):** **`run_turn_end_gates`** — may **retry** with guidance or **fail** the turn.
8. **`finish_successful_turn`** — completion panel, persist session, project memory hooks.

---

## 4. AgentSession (`magent/core/execution_loop.py`)

`AgentSession` holds everything for one chat session:

| Field / behavior | Role |
|------------------|------|
| `workspace` | User project root (all relative paths) |
| `model_id` | Active coder model id on llama/LM Studio |
| `permission` | `READ_ONLY` / `EDIT` / `FULL` (`config.PermissionMode`) |
| `ask_mode`, `planning_mode` | ASK / PLAN / ACT (`magent/core/agent_mode.py`) |
| `messages` | OpenAI-format history (system rebuilt via `refresh_system_prompt`) |
| `backups` | Pre-edit file snapshots (`magent/security/backups.py`) |
| `session_record` | Persisted session JSON |
| `run_turn` | Main agent loop |
| `persist` | Save after turn or exit |

**Parallel:** Desktop bridge runs `run_turn` on a **worker thread** with `BridgeAgentUI` implementing the same `AgentUI` surface as Textual.

---

## 5. Modes: PLAN / ASK / ACT and permissions

| Mode | Session flags | Tools |
|------|---------------|--------|
| **ACT** (default) | `planning_mode=False`, `ask_mode=False` | Full surface (tier-filtered), edits per permission |
| **ASK** | `ask_mode=True`, permission stashed → read-only | Read/search/validate/smoke read paths only |
| **PLAN** | `planning_mode=True` | **No tools** — model outlines in chat only |

Slash: `/act`, `/ask`, `/plan` — `magent/interface/commands.py`, `magent/core/agent_mode.py`.

**Permissions** (`/permissions`): read-only → edit → **full** (shell). Shell always needs FULL; package installs prompt via `magent/security/confirm.py`.

**update_plan writes:** require **ACT** (not Ask/Plan) and edit permission. Reads (`action=read`) work in more modes.

---

## 6. Harness: EDIT vs EXPLORE and step budgets

Default: **`MAGENT_HARNESS_SIMPLE_MODES=1`** (`config.HARNESS_SIMPLE_MODES`).

| Harness | When | Default max steps |
|---------|------|-------------------|
| **EXPLORE** | ASK, read-only, vision Q&A, tool-free | `MAX_READ_TURN_ITERATIONS` (~20–24) |
| **EDIT** | Normal fix/build turns | `MAX_HARNESS_EDIT_ITERATIONS` (default **26**, tied to `EDIT_ITERATION_CAP`) |

Legacy per-intent caps (`MAX_WEB_REPAIR_ITERATIONS`, etc.) apply when `HARNESS_SIMPLE_MODES=0`.

**`magent/core/turn_budget.py`** (stability, Dec 2025):

- **Strategy pivot** at step **15** if no edit yet (`EDIT_STRATEGY_PIVOT_AT`).
- **One retry** if first reply has **no tool calls** on edit/fix tasks.
- **Nudge** to run `run_tests` / `run_check` before done when project has tests.

**Progress bonuses:** `maybe_extend_step_budget` — capped at `MAX_HARNESS_EDIT_ITERATIONS` (not unbounded `MAX_AGENT_ITERATIONS`).

**Harness user suffix:** `[mAgent EDIT]` block in `magent/core/harness_turn.py` (stripped from older turns via `magent/core/harness_user_suffix.py` for prompt-cache stability).

---

## 7. Intent system (`magent/core/intent_signals.py`)

Routes **turn mode flags** and **gate behavior** without relying on English-only keywords.

**Examples of derived flags** (`TurnModeState` in `magent/core/turn_mode.py`):

- `web_repair_turn` — broken JS/HTML behavior in static projects
- `scoped_edit_turn` — user named files (`css`, `scripts.js`)
- `minimal_edit_turn`, `contrast_edit_turn`, `layout_edit_turn`, `ui_feature_turn`
- `vision_qa_turn` vs `vision_fix_turn` — describe image vs fix from screenshot
- `snapshot_copy_turn` — prefer `copy_file` over read+write

**`user_fix_intent`**, **`user_has_edit_intent`**, **`user_read_only_intent`** drive auto-continue on empty replies and read-only routing.

**Stability suffixes** (`magent/core/stability_guidance.py`): revert, extend-existing, snapshot copy, **usages-first** for renames/shared CSS (`find_references` before edit).

---

## 8. Tool system

### 8.1 Dispatch

- **Schemas:** `tool_registry.tool_schemas(...)` — OpenAI function definitions.
- **Execute:** `execute_tool(name, arguments_json, ToolContext)` → `magent/tools/*`.
- **Cut-off writes:** when a reply hits the length limit inside `write_file`, `salvage_truncated_write_call` (`magent/tools/write_file_guard.py`) saves the finished lines of a new file and asks the model to continue with `append=true`. Existing files are never overwritten by a partial reply.
- **Context:** `ToolContext` carries permission, backups, digests, fix plan, ask/plan flags.

### 8.2 Tool catalog (bundled)

| Category | Names |
|----------|--------|
| **Navigation** | `list_directory`, `project_tree`, `find_files`, `search_in_files`, `find_references`, `outline_file`, `repo_map` |
| **Read** | `read_file`, `read_block` |
| **Write / edit** | `write_file`, `edit_file`, `apply_patch`, `replace_block`, `replace_lines` |
| **Filesystem** | `create_directory`, `rename_file`, `move_file`, `copy_file`, `delete_file` |
| **Project checks** | `run_tests`, `run_check`, `validate_syntax`, `verify_file` |
| **Web** | `run_web_smoke`, `ensure_runtime_verify`, `verify_runtime`, `fix_css_duplicate_selectors`, `inline_scripts` (make a page work from `file://`) |
| **Web search** | `web_search`, `web_fetch` — `magent/tools/web_search.py`; offered in Ask and Agent mode unless the internet switch is off (`tool_registry.web_search_active`), capped per turn. Results set `ToolContext.web_tainted` and `web_urls`; page text is wrapped in an untrusted-data marker. Results carry `sources` [{url, title}] that Desktop shows as site icons. |
| **Shell / git** | `run_terminal` (`background=true` for servers/watchers), `background_process`, `git_status`, `git_diff`, `git_log`, `git_commit` |
| **Git network** | `git_fetch`, `git_pull` (ff-only), `git_clone`, `git_push` — `magent/tools/git_remote.py`; offered only in ACT when the request is about git (`intent_signals.user_git_remote_turn`, `include_git_remote`). No force, tags, refspecs or remote deletes. |

### Internet switch (Phase 3N)

| Piece | Location |
|-------|----------|
| Mode off / ask / on, precedence, `decide()`, activity log, `magent internet` CLI | `magent/security/internet.py` |
| Network shell-command classifier (downloads, git network, installs, publish, wrappers) | `magent/security/network_policy.py` |
| Tool call → online action (query, URL origin, git describe, remote MCP) | `magent/core/internet_gate.py` |
| Gate in the loop (block / confirm / session approvals `AgentSession.internet_approved`, autonomous refusal) | `magent/core/execution_loop.py` after `tool_needs_confirmation` |
| Cloud model block when off | `providers/registry.check_usable`, `core/llm_chat.complete_chat` |
| Remote MCP not connected when off | `core/mcp_hub._connect` |
| verify.yaml network hooks skipped when off | `tools/project_verify.evaluate_verify_gate` |
| `/internet`, sidebar line | `interface/commands.py`, `core/agent_mode.internet_markup` |
| Tests | `tests/test_internet.py` (matrix, classifier golden list, taint, injection fixture, bare-repo push, loop) |
| **Planning** | `report_issues`, `update_plan` |
| **Skills** | `list_skills`, `load_skill` |
| **Safety** | `list_file_backups`, `restore_file` |
| **Meta** | `run_edit_evals` |
| **Optional** | Figma tools if enabled — read from the opencode-figma plugin and chosen per request (`core/figma_catalog.py`, `core/figma_turn.py`, `bridge/figma_invoke.mjs`); **MCP** as `mcp__server__tool` |

**Slim tier** (`MAGENT_HARNESS_SIMPLE_MODES` or `MAGENT_TOOL_TIER=slim`): ~15 core tools + static-web extras when `index.html` detected (`magent/core/tool_tiers.py`). Legacy patch tools gated by `MAGENT_LEGACY_PATCH_TOOLS`.

### 8.3 Local tool-call healing (`magent/core/tool_call_heal.py`)

Before a structured LLM repair pass, mAgent fixes weak JSON:

- Path/content aliases (`file` → `path`, `body` → `content` for `write_file`).
- **`update_plan`:** `normalize_update_plan_args` maps `content`/`body`/`plan` → **`text`**; infers `action=set` when checklist text present (`magent/tools/skills_tools.py`).
- Safe defaults for `list_directory`, etc.

### 8.4 Edit tools highlights (`magent/tools/filesystem.py`, `magent/tools/patch_apply.py`)

- **`edit_file`:** exact / relaxed match; line-number strip; batch edits with syntax-gate rollback. A batch that fails part-way is retried against the pre-batch file (`magent/core/edit_batch_anchor.py`): when every `old_string` is unique in the file the model read and none overlap, edits apply bottom-to-top with original-line context added where an earlier edit created a duplicate. Batch items honour `end_string`. An ambiguous `old_string` returns `ambiguous: true`, `match_lines`, and the failing `edits[i]`; `magent/core/edit_failure_ladder.py` then asks for a distinguishing line instead of a re-read.
- **`apply_patch`:** fuzzy hunks; failure ladder nudges to `read_file` + `edit_file`.
- **Backslashes and quotes** in edit text are kept as the model sent them unless the text is clearly over-escaped, e.g. `class=\"card\"` with no bare quote (`magent/core/edit_string_normalize.py`). Patch context lines are always kept from disk.
- **`copy_file`:** single copy for snapshots (no read/write round-trip).
- **Post-edit `repair_hints`** for nullable TS, event delegation, shared CSS (`magent/core/edit_repair_hints.py`).

**Undefined names** (`magent/tools/undefined_names.py`): after an edit, names that nothing defines are put on the tool result as `undefined_names`, also in other files when the edit removed or renamed a function. The turn-end gate asks once if they are still there and never fails the turn. Python (`symtable`) and plain JS/inline scripts; TypeScript is left to `tsc`. It stays silent when unsure (star imports, libraries from a CDN, very large projects).

**`edit_file` errors:** an ambiguous `old_string` returns `places` (line, function, line above); repeating an edit that is already on disk says so instead of applying it twice.

### 8.5 Skills & plan

- Skills live in `<workspace>/.local-agent/skills/` and `magent/starter-skills/` seed (25 bundled: web, games
  incl. three.js, Office files via Python — Excel/Word/PDF/PowerPoint —, data analysis, docs, web research,
  scripts, REST APIs, SQL, refactor, code review, git, debugging, tests).
- **Automatic:** up to two skills that fit the request are added to the user message (`magent/core/skills.py` `select_skills`, `MAGENT_SKILLS_AUTO=0` turns it off). A skill fits when one of its `triggers:` words is in the request or the user writes its name. `packages: react, vite` limits it to projects whose `package.json` has one of them:

  ```
  ---
  name: my-invoices
  description: How invoices work in this project.
  triggers: invoice, vat, billing
  ---
  ```
  A trigger also matches longer words (`drag` → `dragging`); `excel$` matches the whole word only (not
  `excellent`). `needs: code` skips the skill in a workspace without project files unless the user names it
  (debugging and refactoring make no sense in an empty folder). Every bundled skill has a routing case in
  `tests/test_skill_selection.py`.
- `list_skills` / `load_skill` stay off unless `MAGENT_TOOL_SKILLS=1`. Prompt text must not name tools that are not offered (`tests/test_skill_selection.py` checks this).
- **`update_plan`:** reads/writes `<workspace>/.local-agent/plan.md` (`magent/tools/skills_tools.py`).
  - Actions: `read` | `set` | `append` | `clear`.
  - **`set`/`append` require non-empty `text`** (markdown checklist).
  - On failure, loop attaches example JSON (`magent/core/execution_loop.py`).

---

## 9. Trust gates (completion)

When the model tries to end a turn with assistant text, **`run_turn_end_gates`** runs in order (`magent/core/turn_end_gates.py` → `magent/core/turn_gates.py`):

| Gate | Purpose |
|------|---------|
| **syntax** | Touched files pass validators |
| **typecheck** | `tsc --noEmit` when TS touched |
| **web_smoke** | Playwright smoke when in scope |
| **runtime_verify** | `.local-agent/runtime-verify.yaml` behavioral steps |
| **tests** | Regression vs turn-start test baseline |
| **verify** | Project `.local-agent/verify.yaml` hooks |
| **read_before_edit** | Edited files were read this turn |
| **delivery** | Named deliverables exist / hashes |
| **work_claim** | Model did not claim fix with zero disk edits |
| **target_file** | Named paths valid on disk |
| **act_report** | Optional ACT closure sections (`MAGENT_ACT_REPORT_GATE`) |

**Outcome:** `retry` pushes guidance and continues tool loop; `fail` returns error to user; `proceed` finishes turn.

**Verify loop guard:** `magent/core/verify_loop_guard.py` — stop redundant smoke/validate after green + “done” prose.

---

## 10. LLM stack

| Module | Role |
|--------|------|
| `magent/core/llm_chat.py` | Chat + streaming + tool calls |
| `magent/core/openai_client.py` | Client factory |
| `magent/core/lmstudio.py` | List/load models, reconcile session model |
| `magent/core/llama_server.py` | Start/stop coder + vision servers |
| `magent/core/llm_structured_tools.py` | Llama JSON/tool repair pass |
| `magent/core/llm_retry.py` | Transient HTTP retry |
| `magent/core/context_manager.py` | Trim tool output, token estimates |
| `magent/core/context_compact.py` | Summarize old turns when context full |
| `magent/core/turn_history.py` | Before a new turn: keep requests and answers, drop old tool output |
| `magent/core/turn_economy.py` | Outline first for long files, no second read of visible text, shell-repeat guard |
| `magent/core/issue_ledger.py` | Open issues + hand-off note in `<workspace>/.local-agent/issues.json`; "continue" resumes it |
| `magent/tools/file_outline.py` | Line range of each function/class/rule; `read_file(symbol=…)` and the map use it |
| `magent/core/model_profiles.py` | Per-family temperature / prompt addons |
| `magent/core/capabilities.py` | Model capabilities + tier (`compact` / `standard` / `large` / `frontier`); tier sets step, context and prompt-size knobs each turn unless env, `/settings` or the workspace profile set them (`MAGENT_MODEL_TIER` pins). Trust gates are never tier knobs. Tests: `tests/test_capabilities.py` |

**Passes:** `AgentSession.run_turn` runs `_run_pass` up to `MAGENT_FIX_PASSES` times (default 4, evals 1). A new pass starts with a fresh context when saved issues are open or the step limit was hit, and only if the last pass changed something. At the step limit the turn reports "Not finished" instead of success.

**Structured tools:** `MAGENT_LLAMA_STRUCTURED_TOOLS`, grammar `grammars/tool-calls.gbnf` — see [EXPERIMENTAL_LLM.md](EXPERIMENTAL_LLM.md).

**Model switch:** `magent/core/model_switch.py`, `magent/core/coder_model_catalog.py`; Desktop routes list/switch through core (`reconcile_model_choice` keeps user pick).

---

## 11. Vision

- Optional **VLM** on `:8081` (`MAGENT_VISION_LLAMA_MODEL`, `magent/core/vision_bridge.py`). Wrap every call in `llama_server.vision_server()`: it loads the model for that block and unloads it after. Only turns with an attached image use it.
- User attaches via `/attach`, paste path, or clipboard (Windows).
- **Vision Q&A:** text-only answer, no project edits.
- **Vision fix:** summary injected; full edit tools allowed.
- Smoke vision review optional — [PLAYWRIGHT_VERIFY.md](PLAYWRIGHT_VERIFY.md).

---

## 12. State on disk

### Install / agent state (`config.AGENT_STATE_DIR`, resolved in `magent/paths.py`)

- `sessions/<id>.json` — conversation + workspace pointer
- `backups/` — per-workspace edit backups
- `logs/` — audit, turn trace, step events (`MAGENT_STEP_TRACE`)
- `ui_settings.json` — `/settings` toggles (mirrors many `MAGENT_*` envs)
- `mcp_servers.json` — user MCP servers; `mcp_auth.json` — sign-in tokens (unencrypted)
- Llama logs when auto-started

Location (`magent/paths.py`): `MAGENT_AGENT_STATE_DIR` → portable kit (`magent-kit.json` found) keeps
`<install>/.local-agent/` → per-user folder (`%LOCALAPPDATA%\mAgent`, `~/.local/state/magent`,
`~/Library/Application Support/mAgent`). On first use of the per-user folder, the old `<install>/.local-agent/`
files are copied once (never moved or overwritten; marker `.migrated-from-install`).
`MAGENT_STATE_DIR` still moves only `sessions/`, `backups/` and `logs/`.

### Per-workspace (`<project>/.local-agent/`)

- `project_memory/` — analyzer output
- `skills/`, `plan.md`, `rules.md`, `verify.yaml`, `runtime-verify.yaml`
- `magent.profile.yaml` — optional MCP/repo_map profile
- `mcp.json` — project MCP servers (need user approval)
- `edit_repair/fixtures/` — optional local eval fixtures

**Sessions:** saved after each completed turn and on exit — no `/save` command.

---

## 13. Security

- **Protected paths:** `.env`, `.git`, etc. — `magent/security/workspace_guard.py`, `magent/security/protected_paths.py`
- **Reads outside the workspace:** read/list/search tools ask first (`outside_read_request` in `magent/security/confirm.py`); approval covers that file or folder tree for the session (`AgentSession.read_grants`). Write tools always use the strict `resolve_in_workspace`. `mcp_auth.json` is refused by both.
- **Shell:** FULL permission + confirm; PowerShell on Windows; exfil patterns — [SHELL_SAFETY.md](SHELL_SAFETY.md)
- **Package installs:** detected and confirmed — `magent/security/package_install.py`
- **Read-only / ask:** write tools blocked at registry

---

## 14. Slash commands (reference)

Implemented in `magent/interface/commands.py` (Textual may overlay passive cmds during turns):

| Command | Summary |
|---------|---------|
| `/help` | Help text |
| `/clear` | Wipe messages; rebuild system prompt |
| `/new` | New session id, fresh backups store |
| `/sessions`, `/resume <id>` | List / load session |
| `/history`, `/diff`, `/rollback`, `/undo` | Backups |
| `/memory`, `/project` | Memory; `/project analyze` rescans |
| `/plan`, `/ask`, `/act` | Mode |
| `/permissions` | read-only / edit / full |
| `/workspace`, `/model` | Switch workspace or model |
| `/attach` | Image for vision |
| `/settings`, `/status`, `/verbose` | UI + diagnostics |
| `/doctor`, `/server`, `/serverlog` | Health + llama logs |
| `/remember [fact]`, `/forget <n>` | Project notes (`magent/memory/project_notes.py`; also the `remember` tool and "remember: …" messages) |
| `/processes [stop [id]]` | Background apps (`magent/core/background_processes.py`) |
| `/mcp` | MCP servers: list, add, sign in, tools ([MCP.md](MCP.md)) |
| `/smoke`, `/smokefix` | Web smoke passes |
| `/verify` | Project verify.yaml |
| `/edit-evals` | Plumbing/live edit-repair evals |
| `/exit`, `/quit` | Persist and quit |

---

## 15. mAgent Desktop (separate repo)

- **Repo:** [magent-desktop](https://github.com/mmilde-tech/magent-desktop)
- **Bridge:** `bridge/magent_desktop_bridge/` — FastAPI + WebSocket → `bootstrap()` + `AgentSession.run_turn`
- **Core sync:** `MAGENT_CORE_PATH` / `PYTHONPATH` to this repo; **git pull + restart Desktop** applies core changes without reinstalling the `.exe`.
- **Details:** [DESKTOP_EDITION.md](DESKTOP_EDITION.md), magent-desktop `docs/ARCHITECTURE.md`, `docs/CORE_SYNC.md`.

---

## 16. Evaluations

### 16.1 Intent fixtures

- `magent/evals/fixtures/intent/*.json` — expected `TurnModeReport` fields.
- Run: `python scripts/run_evals.py --intent-report`.

### 16.2 Edit-repair (bundled 12 fixtures)

- `magent/evals/edit_repair/fixtures/<name>/` — `project/`, `task.txt`, `check.py`, `must_still_pass.py`.
- **Plumbing:** broken tree still fails check, guard passes.
- **Live:** headless `run_turn` per fixture; scores in gitignored `magent/evals/edit_repair/baselines/`.

```powershell
python scripts/run_edit_evals.py --plumbing-only
python scripts/run_edit_evals.py --live --runs 3 --write-baseline --model <id>
python scripts/run_edit_evals.py --live --fixture ts_missing_null_check,web_shared_css_class
```

- **Model metadata:** `recorded_eval_model` on each row; review markdown includes model column.
- **Docs:** [EDIT_EVAL_LIVE.md](EDIT_EVAL_LIVE.md), [EVALS.md](EVALS.md).

**Note:** Fixture `web_event_delegation` is a **minimal** slider/delegation sample — same bug class as a gradient generator, not your real project tree.

### 16.3 Mid-size project tasks and repo_map

- `python scripts/run_edit_evals.py --mid --plumbing-only` / `--mid --live` — eight tasks on a pinned 400-file project ([README](../evals/edit_repair/mid/README.md)). Run it before and after changes to prompts, gates, or context.
- `python -m evals.repo_map.run` — no model needed: is the right file near the top of `repo_map`? Add a case when the map misses.

### 16.4 Test environment

```powershell
pip install -r requirements.txt -r requirements-dev.txt
python scripts/check_test_env.py
python -m unittest discover -s tests -q
```

---

## 17. Configuration

**Authoritative:** `magent/config.py` (environment variables) and `magent/core/user_settings.py` (`SETTING_REGISTRY` ↔ `/settings`).

### 17.1 High-impact env vars

| Variable | Meaning |
|----------|---------|
| `MAGENT_LLAMA_SERVER`, `MAGENT_LLAMA_MODEL` | Auto-start coder |
| `MAGENT_VISION_LLAMA_MODEL` | Optional VLM :8081 |
| `MAGENT_LM_STUDIO_HOST` | LM Studio URL if not using llama-server |
| `MAGENT_STATE_DIR` | Session/backup location |
| `MAGENT_HARNESS_SIMPLE_MODES` | EDIT/EXPLORE harness (default on) |
| `MAGENT_MAX_HARNESS_EDIT_ITERATIONS` | Edit step cap (default min(40, **26**)) |
| `MAGENT_EDIT_ITERATION_CAP` | Hard ceiling for edit budget (26) |
| `MAGENT_EDIT_STRATEGY_PIVOT_AT` | Stall pivot step (15) |
| `MAGENT_PROBE_LOOP_NUDGE_AT`, `MAGENT_PROBE_LOOP_STOP_AT` | Edits to the model's own debug/repro scripts (`magent/core/probe_files.py`) with no project edit: nudge at 3, hand-off at 6 (0 = off). Probe edits never extend the step budget |
| `MAGENT_LLAMA_CHECKPOINT_MIN_STEP` | `--checkpoint-min-step` added at llama-server start when supported (2048; 0 = off) |
| `MAGENT_MAX_AGENT_ITERATIONS` | Absolute ceiling (legacy modes) |
| `MAGENT_LLM_MAX_TOKENS` | Longest single reply (16384; 8192 when the context size is unknown) |
| `MAGENT_COMPACT_SYSTEM_PROMPT` | Shorter system prompt |
| `MAGENT_TOOL_TIER` | `slim` / full |
| `MAGENT_STREAM_VERBOSE` | Full streaming in log |
| `MAGENT_MCP` | Enable MCP (`1` default; runs only configured + approved servers) |
| `MAGENT_ACT_REPORT_GATE` | Require closure sections on edits |

Full list: `rg '^[A-Z_]+ = ' magent/config.py` and `SETTING_REGISTRY` in `magent/core/user_settings.py`.

---

## 18. Where to change behavior (cheat sheet)

| Goal | Start here |
|------|------------|
| New tool | `tools/<name>.py`, register in `magent/core/tool_registry.py`, tier in `magent/core/tool_tiers.py`, tests |
| Stricter “done” checks | `magent/core/turn_gates.py`, wire in `magent/core/turn_end_gates.py` |
| Turn mode / step budget | `magent/core/turn_mode.py`, `magent/core/harness_mode.py`, `magent/config.py` |
| User-message hints | `magent/core/turn_setup.py`, `magent/core/stability_guidance.py`, `magent/core/edit_turn_guidance.py` |
| System prompt | `magent/core/conversation.py` |
| Slash command | `magent/interface/commands.py` |
| MCP servers | `magent/core/mcp_config.py`, `magent/core/mcp_client.py`, `magent/core/mcp_hub.py`, `magent/core/mcp_oauth.py`, `magent/interface/mcp_commands.py`; agent setup/test tools `magent/tools/mcp_setup.py` (offered via `intent_signals.user_mcp_setup_turn`) |
| Reads outside the workspace | `magent/security/workspace_guard.py`, `magent/security/confirm.py` |
| Reply limit / cut-off writes | `magent/core/llm_limits.py`, `magent/tools/write_file_guard.py` |
| Model / server startup | `magent/core/llama_server.py`, `magent/core/startup.py` |
| Desktop protocol | magent-desktop `bridge/` + `interface` AgentUI implementations |
| Eval fixture | `magent/evals/edit_repair/fixtures/` |
| Post-edit nudges | `magent/core/edit_repair_hints.py`, `magent/core/tool_batch_guidance.py`, `magent/core/edit_failure_ladder.py` |
| Batch `edit_file` collisions | `magent/core/edit_batch_anchor.py`, `magent/core/tool_registry.py` (`_apply_batch_anchored`) |

---

## 19. Related documentation index

| Doc | Topic |
|-----|--------|
| [QUICKSTART.md](QUICKSTART.md) | Windows install |
| [FEATURES.md](FEATURES.md) | Full user feature list, start flags, sessions (moved from README) |
| [CONFIGURATION.md](CONFIGURATION.md) | `magent/config.py` defaults + env vars (moved from README) |
| [LLAMA_SERVER.md](LLAMA_SERVER.md) | Coder server |
| [MAGENT_KIT.md](MAGENT_KIT.md) | Portable kit |
| [TRUST_AND_VERIFICATION.md](TRUST_AND_VERIFICATION.md) | Gates phases |
| [RUNTIME_VERIFY.md](RUNTIME_VERIFY.md) | Behavioral yaml |
| [PLAYWRIGHT_VERIFY.md](PLAYWRIGHT_VERIFY.md) | Smoke |
| [RELIABLE_STATIC_WEB.md](RELIABLE_STATIC_WEB.md) | Static web playbook |
| [MCP.md](MCP.md) | MCP servers |
| [SKILLS.md](SKILLS.md) | Skills: your own, starter, Anthropic's public skills (approval, pinned download, `/skills`) || [STABILIZATION.md](dev/STABILIZATION.md) | Reliability program |
| [DESKTOP_EDITION.md](DESKTOP_EDITION.md) | Desktop |
| [ROADMAP.md](ROADMAP.md) | Done / planned |
| [NEXT_IMPROVEMENT_PLAN.md](dev/NEXT_IMPROVEMENT_PLAN.md) | Maintainer phases |
| [V1_LAUNCH_PLAN.md](dev/V1_LAUNCH_PLAN.md) | 1.0 launch plan |

---

## 20. Principles (do not fight these)

1. **Verify paths and bytes** — gates exist because local models hallucinate “fixed”.
2. **read → patch → validate → done** — prefer small edits over whole-file writes.
3. **Keep prompts stable** — harness suffixes stripped from old user turns for cache-friendly chats.
4. **Local-first** — no mandatory cloud. MCP is available by default, but nothing runs until the user adds or approves a server.
5. **Tests for gates and intent** — regressions here hurt every user.

---

## 21. Recent core changes (for baseline comparison)

- **Step cap 26** + stall pivot + empty-first-reply retry + project-check nudge (`magent/core/turn_budget.py`).
- **Edit-repair:** guarded TS check; shared-CSS fixture includes real `.title` + `index.html`.
- **Eval runner:** model on each row, comma-separated `--fixture`.
- **`update_plan`:** `text` normalization from `content`/`body`/etc.; failure hints (commit on `main`).

- **MCP module:** local + remote servers, OAuth, `/mcp`, Desktop panel ([MCP.md](MCP.md)); replaces the stdio-only client.
- **Reads outside the workspace** with user approval; writes stay strict.
- **Reply limit 16384** and recovery of cut-off `write_file` calls (`append`).
- **Backslash fidelity** in `edit_file` / `apply_patch`.
- **`repo_map`** ranks by word rarity with names and paths weighted (`magent/core/repo_map.py`): up to 6000 files, `.gitignore` respected, more languages, line numbers. Right file in the top 3 for 12 of 12 test questions (was 0).
- **`run_check`** picks a fitting check when `kind` is empty or does not fit; **`run_tests`** is offered only when the project has tests.
- **`inline_scripts`:** local ES modules put into the page so it opens from `file://`. The turn hint and turn-end gate (`magent/tools/inline_scripts.py` `_FILE_URL_SIGNALS`) fire on `file://` in the user message or on a pasted browser error ("Cross-Origin Request Blocked", "blocked by CORS policy", "origin 'null'").
- **`verify_runtime`:** steps are `{"<step>": ...}` objects; `magent/tools/runtime_assertions.py` `normalize_step` also accepts `{"type": ..., "selector"/"ms"/"expression": ...}`. Unsupported steps return `step_format_error: true` with the valid shapes (page not judged).

When comparing live eval scores across commits, always note **model id**, **harness flags**, and whether **fixture definitions** changed.