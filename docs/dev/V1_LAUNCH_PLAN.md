# mAgent 1.0 — launch plan

Maintainer plan for the major update before mAgent is presented publicly.
Written 2026-12-22 against `main` @ `d967c30` (777 tests green).

**Goal:** mAgent runs at its full potential on *every* setup — a 4 GB GPU, a 24 GB GPU, a Mac later, or a
cloud model such as Claude — and stays as stable as it is today on the smallest one.

---

## 1. Principles (apply to every phase)

1. **Local-first, cloud optional.** Default install never contacts a cloud model. Cloud providers are
   opt-in, clearly labelled in the UI, and can be locked off.
2. **Trust gates are the product.** Syntax, delivery, work-claim, target-file and runtime-verify gates stay
   on for every model and every hardware tier. Only *budgets and nudges* scale with model strength.
3. **No setup is the "reference" setup.** Nothing in code or defaults may assume one GPU, one model, one OS.
   (Today `config.py` defaults to `--n-cpu-moe 48 -c 49152`, tuned for one 4 GB MoE setup.)
4. **Windows first, Mac-ready.** Windows ships at 1.0. All OS-specific code goes behind one platform layer
   so the Mac version is packaging work, not a rewrite.
5. **Nothing breaks for existing users.** Every `MAGENT_*` env var keeps working through 1.x; old sessions
   load; Desktop keeps working at each step.
6. **Measured, not guessed.** Every phase that touches the agent loop is checked against the Phase 0 eval
   baseline. A phase that lowers the small-GPU score does not land.

---

## 2. What the code looks like today (facts this plan is built on)

| Area | Today | Consequence |
|------|-------|-------------|
| Model access | One `OpenAI` client (`core/openai_client.py`) pointed at llama-server or LM Studio; host var is `MAGENT_LM_STUDIO_HOST` | No Ollama, no cloud, no Claude |
| Choke point | Agent-loop calls go through `core/llm_chat.complete_chat()` (~12 call sites in `execution_loop.py`) + `vision_bridge.py`, `web_smoke_vision.py`, `memory/project_analyzer.py` | Provider layer can be added behind one façade |
| Message format | OpenAI chat dicts; `ChatCompletionMessage` types used in `llm_chat`, `tool_call_parse`, `tool_call_heal`, `structured_tool_policy`, `llm_structured_tools` | Keep this as the internal format; translate at the edge |
| Context limit | `llm_limits.effective_context_char_limit()` returns `min(CONTEXT_LIMIT_CHARS=120000, …)` | A 1M-token model is capped at ~30k tokens of history |
| Small-model knobs | `TOOL_SCHEMA_COMPACT`, `COMPACT_SYSTEM_PROMPT` on by default; 40 steps; 120 edited lines/file/turn; tool-call heal/repair always on | Strong models are held back by limits meant for small ones |
| History handling | `context_manager.trim_context()` shrinks old tool results / drops oldest messages in place; system prompt is refreshed between steps | Breaks llama-server KV-cache reuse, Claude prompt caching, and Claude's preserved-thinking check |
| Hardware | `MAGENT_POWER_PROFILE` / `MAGENT_LOW_MEMORY` switches only; no detection | User has to know llama.cpp flags |
| OS coupling | ~90 OS-specific sites in 26 files (top: `config.py` 16, `shell_runtime.py` 14, `llama_server.py` 14, `mcp_client.py` 8); `taskkill`, registry env reads, PowerShell rewrite | Mac/Linux need a platform layer |
| Packaging | Top-level modules `config`, `main` and packages `core`, `tools`, … ; 472 absolute imports; state under the install dir (`APP_DIR/.local-agent`) | Can't publish to PyPI; pip-installed state would land in site-packages |
| PyPI name | `magent` is **taken** on PyPI (checked 2026-12-22); `magent-cli`, `magent-agent` free | Distribution needs another name; the command can stay `magent` |
| Desktop | `magent-desktop` bridge imports `core.*`, `security.*`, `memory.*`, `interface.*`, `config` via PYTHONPATH | Package move needs a compatibility shim |
| Secrets | `mcp_auth.json` (OAuth tokens) stored as plain JSON in state dir | Must move to OS keychain before API keys are added |
| Headless | No non-interactive mode; UI contract is `interface/ui_protocol.AGENT_UI_METHODS` | Headless = one more UI implementation |
| Verification | Deep for HTML/CSS/JS; tests for pytest/unittest/cargo/npm; syntax for py/js/ts/css/html | Other languages get weaker gates |

---

## 3. Phase order and why

```
Preview  Low-risk launch items (24.12.2026)     → 0.2.0
Phase 0  Decisions + baseline                (no code)
Phase 1  Package restructure + user state dirs   → 0.3.0
Phase 2  Platform layer (Win now, POSIX ready)   → 0.3.x
Phase 3  Provider layer (Ollama, OpenAI-compat, Claude) → 0.4.0
Phase 3N Internet switch (off / ask / on; web + git network in ACT) → 0.4.x
Phase 4  Capability profiles + hardware auto-tune      → 0.5.0
Phase 5  Append-only, cache-friendly context           → 0.5.x
Phase 6  Headless mode + benchmarks                     → 0.6.0
Phase 7  Verification beyond web                        → 0.7.0
Phase 8  Launch readiness (docs, community, release)    → 1.0.0
Phase 9  macOS (after 1.0)                              → 1.1

Track S  Skills (parallel, after Phase 1 merge) — see SKILLS_PLAN.md
  S1 Skill system upgrade (multi-file skills, packs, selection, checks) → with 0.3.x
  S2 Pilots: simulation-core, design-direction
  S3 Packs: physics, design, apps, education, chemistry, biology, mechanical (alongside Phases 3–7)
```

- **Phase 1 first:** it is a large mechanical move. Doing it while the tree is clean and before new modules
  exist keeps every later diff small and reviewable.
- **Phase 2 before 3:** providers add new processes (Ollama detection, keychain) — they should be written
  against the platform layer from day one.
- **Phase 3 before 4:** capabilities come from providers (`/props`, Ollama `/api/show`, Anthropic Models API).
- **Phase 5 gates "Claude out of preview":** Claude works after Phase 3 but is expensive and loses
  thinking continuity until context handling is append-only.
- **Phase 6 needs 3+4:** benchmarks only mean something once mAgent can run every model class properly.
- **Track S after Phase 1:** the skill loader lives in `magent/core/skills.py` and skill data in the package;
  starting before the merge would mix two large diffs. Pilots are measured against the Phase 0 baseline.
  Full plan: [SKILLS_PLAN.md](SKILLS_PLAN.md).

Effort sizes: S ≈ days, M ≈ 1–2 weeks, L ≈ 2–4 weeks (one maintainer + agents).

---

## Release scope for 24.12.2026 (public preview — approved, implemented 2026-12-22)

Phases 1–8 are months of work, not days. Rushing the package move or the provider layer into two days
would trade away the stability this plan exists to protect. Proposal: **24.12 = public preview `0.2.0`**
with only low-risk changes; 1.0 follows the phases below.

| In 24.12 (low risk) | Not in 24.12 (announced on the public roadmap) |
|---------------------|-----------------------------------------------|
| Apache-2.0 `LICENSE` + `NOTICE`, file headers updated | Package restructure / PyPI (`magent-agent`) — Phase 1 |
| README: real date, "preview" status, honest scope (Windows, llama-server / LM Studio), roadmap link, privacy text unchanged (still true) | Ollama, OpenAI-compatible, Claude — Phase 3 |
| `CONTRIBUTING.md` (DCO), `SECURITY.md`, `CODE_OF_CONDUCT.md`, `CHANGELOG.md`, issue/PR templates | Hardware auto-tune, model tiers — Phase 4 |
| Internal plans → `docs/dev/`; Figma setup files → `integrations/figma/` | Headless mode, benchmarks — Phase 6 |
| `magent-web/` removed (maintainer) and README link dropped | macOS — Phase 9 |
| Git tag `v0.2.0` + GitHub Release notes | |
| Full test suite green; manual smoke on the maintainer's setup | |

---

## Phase 0 — Decisions and baseline (S, no code)

| # | Item | Notes |
|---|------|-------|
| 0.1 | **Licence** | **Decided: Apache-2.0 + `NOTICE`.** Apache §4(d) obliges redistributors to keep the NOTICE text, so the "created by M.Milde" credit survives; add a short trademark note for the name/logo. Add DCO sign-off for contributions. |
| 0.2 | **Distribution name** | **Decided: `magent-agent`** (`magent` is taken on PyPI); import package and command stay `magent`. Re-check availability right before first upload. |
| 0.3 | **Eval baseline** | Run `scripts/run_edit_evals.py --live --write-baseline` on the current 4 GB setup; also record avg steps/turn and wall time. Keep results local (AGENTS.md: baselines are not committed). Tag commit `v0.1.3-baseline`. |
| 0.4 | **Version line** | 0.2 → 1.0 as in §3; one `CHANGELOG.md` entry per phase. |
| 0.5 | **Claude access model** | Claude is used through the **Claude API** (Console account: `ant auth login` or `ANTHROPIC_API_KEY`), Amazon Bedrock or Google Vertex. A claude.ai chat subscription is not an API credential (Max/Team/Ultra plans include monthly API credits that are claimed separately on claude.ai). Docs must say this plainly. |

---

## Phase 1 — Package restructure and user state dirs (M) → 0.3.0

> **Status (2026-12-26): done, merged into `main` as 0.3.0** (Desktop: `core-0.3-package` merged, 0.3.60).
> 881 pytest green on Windows; Desktop end-to-end check (`magent-desktop/scripts/e2e_bridge_smoke.py`: chat +
> shell confirm + MCP against a fake model server) passes. Deferred by the maintainer: Linux CI run (runs on
> the next push) and the clean-VM pipx installs on Windows/Linux/macOS. Deviation: migration runs when `config` is first imported
> (one place for CLI, Desktop and scripts) instead of per state file; per-file switches were not needed
> because every state path already derives from `config.AGENT_STATE_DIR` / `STATE_DIR`.

**Goal:** `pipx install magent-agent` works on Windows and Linux; nothing changes for git-clone users or Desktop.

### 1.1 Move code into one package
- `git mv` `core/ tools/ security/ interface/ memory/ evals/ config.py main.py` → `magent/…` (history kept).
- Mechanical import rewrite with a script (`scripts/dev/rewrite_imports.py`):
  `from core.x import y` → `from magent.core.x import y`, `import config` → `from magent import config`.
  **Do not** change `from config import NAME` value-copy semantics in this phase (config has runtime
  re-binding via `global …` in `config.py`); only the module path changes.
- `magent/__about__.py` = single version source; `magent --version`; `python -m magent`.
- `pyproject.toml`: `[project.scripts] magent = "magent.cli:main"`; package discovery `magent*` only.
- `run.bat`, `magent.cmd`, `install-cli.bat`, `.vscode/tasks.json` updated to call `python -m magent`.

### 1.2 Legacy import shim (for Desktop and old scripts)
- `magent/_legacy_imports.py`: a `sys.meta_path` finder that maps `core`, `tools`, `security`, `interface`,
  `memory`, `config` → **the same module objects** under `magent.*` (same object matters: `config` is
  mutated at runtime).
- Enabled only by explicit call `magent._legacy_imports.install()` or `MAGENT_LEGACY_IMPORTS=1`; emits one
  deprecation warning; scheduled for removal in 1.1. Never installed as top-level packages.
- Desktop: step 1 — bridge calls `install()` (works unchanged); step 2 — bridge migrates to `magent.*`.

### 1.3 Package data
- `starter-skills/`, `grammars/tool-calls.gbnf`, `security/model_fingerprints.json`, `bridge/figma_invoke.mjs`
  move inside the package; load via `importlib.resources` (today: `config.APP_DIR / …` in `core/skills.py`,
  `core/figma_config.py`, `core/tool_grammar.py`).

### 1.4 State and config directories
- New `magent/paths.py` using `platformdirs`:
  - Windows `%LOCALAPPDATA%\mAgent\`, Linux `~/.local/state/magent` + `~/.config/magent`,
    macOS `~/Library/Application Support/mAgent` (ready for Phase 9).
- Precedence: `MAGENT_STATE_DIR` → **portable kit mode** (`magent-kit.json` present → keep install-relative,
  as today) → user dir.
- One-time **copy** (not move) from old `<install>/.local-agent/` when the new dir is empty: `sessions/`,
  `backups/`, `ui_settings.json`, `mcp_servers.json`, `mcp_trust.json`, `mcp_auth.json`,
  `coder_models.json`, `active_coder_model.json`, `global_memory.md`, `input_history`. Write a marker file.
- Files to switch from `config.AGENT_STATE_DIR`: `core/coder_model_catalog.py`, `core/llama_server.py`,
  `core/mcp_config.py`, `core/mcp_oauth.py`, `core/user_settings.py`, `memory/global_memory.py`, `main.py`.
- Workspace data stays in `<workspace>/.local-agent/` (unchanged).

### 1.5 Tests and CI
- Update all test imports (same script).
- New CI job: build wheel + sdist → install in clean venv → `magent --version`,
  `python -c "import magent.core.execution_loop"`; assert the wheel contains **no** top-level `core`, `tools`,
  `config`, `main`.
- Tests: legacy shim identity (`import core.execution_loop is magent.core.execution_loop`), state-dir
  precedence, migration copies once and never overwrites.

### Docs to update in this phase
`AGENTS.md` and `docs/CLAUDE_CODE_DEVELOPER.md` "where to edit" tables (all paths change), README layout.

**Done when:** full suite green on Windows + Linux; pipx install works in a clean VM; existing state is
migrated; Desktop runs unchanged with the shim.

---

## Phase 2 — Platform layer (M) → 0.3.x

> **Status (2026-12-26): done, merged as 0.3.1.** `magent/platform/` (`process`, `shell`, `env`, `binaries`,
> `desktop`) + guard test (no allow-list entries needed); POSIX security parity with tests; CI matrix has
> `macos-latest`. Manual Windows check: port-listener detection + tree kill against a real process, Desktop e2e
> (chat + confirm + MCP), full suite 908 green. Pending: first Linux/macOS CI run (next push).

**Goal:** zero behaviour change on Windows; POSIX code paths exist and are tested in CI, so macOS later is
packaging work.

- New `magent/platform/`:
  - `process.py` — pids listening on a port, kill process tree (Windows `taskkill /T`; POSIX process groups
    via `start_new_session=True` + `os.killpg`). Consider `psutil` to replace `netstat` parsing on all OSes.
  - `shell.py` — shell detection (PowerShell 5/7, cmd; bash/zsh), command rewrite rules (`&&` only on PS 5),
    quoting (`shlex.split(posix=…)` lives here only).
  - `env.py` — persistent user env (Windows registry read now in `config._windows_user_env`; POSIX: none —
    config file from Phase 3 replaces it).
  - `binaries.py` — executable suffix, `llama-server` name, `which` with Windows `PATHEXT`.
  - `open.py` — open URL/file (`os.startfile` / `open` / `xdg-open`).
- Move every OS-specific site out of: `config.py`, `core/shell_runtime.py`, `core/llama_server.py`,
  `core/mcp_client.py`, `core/vision.py`, `tools/web_smoke_dev.py`, `tools/validator_capabilities.py`,
  `core/project_test_runner.py`, `security/autonomous.py`, `interface/textual_app.py`, `tools/verification.py`,
  `tools/terminal.py`, `tools/project_diagnostics.py`, `interface/terminal_ui.py`, `interface/commands.py`,
  `core/background_processes.py` and the rest of the grep list.
- **Guard test:** no `sys.platform`, `os.name`, `platform.system`, `taskkill`, `winreg` outside
  `magent/platform/` (grep-based test, with an explicit allow-list for justified exceptions).
- **Security parity (`security/shell_exfil.py`, `security/autonomous.py`):** POSIX patterns — `curl … | sh`,
  `~/.ssh`, `~/.aws`, `~/.config/gcloud`, macOS `security find-generic-password`, `chmod -R 777`, `rm -rf /`
  or `~`, `sudo`, `launchctl`/`crontab` persistence. Update `docs/SHELL_SAFETY.md`.
- **CI:** add `macos-latest` to the test matrix now (catches POSIX bugs early, even before Mac ships).

**Done when:** guard test passes; suite green on Windows/Linux/macOS runners; manual Windows check of
llama auto-start/stop, shell confirm, background processes, MCP stdio servers, Ctrl+C cancel.

---

## Interlude — one-command install (done 2026-12-26, 0.3.2)

Pulled forward from Phase 4.3 / Phase 8 so testers on Linux and macOS can install now: `install.ps1`,
`install.sh`, `magent setup` (hardware probe in `magent/platform/hardware.py`, `magent/core/llama_install.py`,
`magent/core/model_recommend.py`), per-user `config.toml` (`magent/core/user_config.py`, the Phase 3.3 shape with
only `kind = "llama-server"` read so far), `magent doctor`. Auto-tune decision: instead of computing `-ngl` /
`--n-cpu-moe` ourselves (4.3), mAgent leaves placement to llama.cpp's built-in `--fit` (default on since late
2025) and only chooses context size and model size class. The OOM ladder of 4.3 is therefore not needed for
layer placement; context-size fallback remains open.

## Phase 3 — Provider layer (L) → 0.4.0

> **Status (2026-12-26):** part 1 done (0.3.4) — `magent/providers` (Provider, registry, presets),
> env-only implicit provider, `openai-compatible` / `ollama` (via its `/v1` endpoint; `num_ctx` documented,
> native `/api/chat` still open) / `lmstudio` / `llama-server`, `magent provider` CLI, keyring keys, consent +
> cloud lock, doctor, llama extras only for llama-server, live config reads. Part 2 done (0.3.5): `anthropic`
> adapter (`magent/providers/anthropic_adapter.py`; default model now `claude-opus-5-6`; thinking blocks not
> replayed until Phase 5 append-only context). Part 3 done (0.4.0): Bedrock (bedrock-mantle) / Vertex presets,
> provider context sizes (Models API, `/models` fields), roles (compact, vision), usage + estimated cost + session
> budget (`/usage`), MCP tokens in the OS keychain, `/provider` slash command, Desktop Providers page + consent
> dialog (Desktop 0.3.63), `__api_version__` 2. **Still open:** Ollama native `/api/chat` with `num_ctx`
> (Phase 4, needs capability profiles), Microsoft Foundry, session `native` field (Phase 5).

**Goal:** the same task runs on managed llama-server, LM Studio, Ollama, any OpenAI-compatible endpoint
(vLLM, OpenRouter, OpenAI, Groq, DeepSeek, Mistral, LiteLLM …) and Claude — with identical gates.

### 3.1 Design
- **Internal format stays OpenAI chat dicts** (execution loop, context manager, sessions, tests all use it).
  Providers translate at the edge.
- Assistant messages may carry an opaque `native` field (e.g. Anthropic content blocks incl. thinking
  signatures) for faithful replay to the *same* provider. Adapters strip every non-standard key before
  sending to other providers. Sessions persist it (session schema gets a `version` field + loader migration).
- `magent/providers/base.py`:
  - `Provider.complete(request, *, stream, on_live, should_cancel) -> ChatResult`
  - `ChatResult`: normalized message (text, tool_calls[id, name, arguments_json], reasoning_text, native),
    `finish_reason` ∈ {stop, tool_calls, length, refusal, error}, usage {input, output, cache_read, cache_write}.
  - `list_models()`, `model_info(id) -> ModelInfo` (context window, max output, tools, parallel tools,
    vision, thinking style), `health()`.
- `core/llm_chat.complete_chat()` keeps its signature (provider instead of client) and still returns a
  `ChatCompletionMessage`-compatible object, so `execution_loop.py` changes only at client creation
  (`_ensure_client`, lines ~340/378). Tool-call parse/heal/structured repair run only when the provider's
  capability says `tool_calls=text_or_unreliable` (local models), never for native tool APIs.
- **Roles:** `main` (agent loop), `vision`, `compact` (summaries — may be a cheaper model), `smoke_vision`.
  Each role → provider + model. A vision-capable main model receives images directly; the VLM bridge
  (`core/vision_bridge.py`) is used only when it is not.

### 3.2 Providers
1. **`openai_compat`** — base_url, key (env name or keychain), extra headers, per-preset param quirks
   (`max_tokens` vs `max_completion_tokens`, reasoning-effort field). Presets: OpenAI, OpenRouter, Groq,
   DeepSeek, Mistral, Together, vLLM, LiteLLM.
2. **`llama_server`** — `openai_compat` + today's extras (`cache_prompt`, `chat_template_kwargs`, `top_k`,
   `repeat_penalty`, `/props` for `n_ctx`) + managed process (existing `core/llama_server.py`).
3. **`lmstudio`** — `openai_compat` + load/list from existing `core/lmstudio.py`.
4. **`ollama`** — model list (`/api/tags`), capabilities + context length (`/api/show`).
   **Pitfall:** Ollama's default context is small and silently truncates long agent prompts.
   **Decided:** native `/api/chat` endpoint (own translation, tools + streaming) with `options.num_ctx` set
   from the capability profile; verify current Ollama docs at implementation time.
5. **`anthropic`** — official `anthropic` Python SDK, native Messages API (not the OpenAI-compat shim):
   - Translate: system → top-level `system`; tools → `{name, description, input_schema}` with `strict: true`
     where the schema allows; assistant `tool_calls` → `tool_use` blocks; **all tool results of one step in
     a single user message** (splitting them discourages parallel tool calls); images → image blocks.
   - Stream with `client.messages.stream(...)` + `get_final_message()`; `max_tokens` from the Models API
     (default 64000 while streaming). Set `eager_input_streaming: true` on tools, validate each parsed tool
     input against its schema before running it, and check `stop_reason == "max_tokens"` before executing
     tool calls.
   - Thinking: adaptive (omit `thinking` or `{type: "adaptive"}`), `display: "summarized"` so the UI can show
     progress. Effort via `output_config.effort`, set **explicitly** (Opus 5.5 defaults to `medium`):
     planning/recovery steps `high`, routine edit steps `medium`, compaction/summary role `low`; user-tunable.
   - Never send: `thinking: disabled`, `budget_tokens`, `temperature`/`top_p`/`top_k` (model profiles must
     skip sampling for this provider), forced `tool_choice` `any`/`tool` (400 on current models → use `auto`).
   - Pass assistant content blocks back **unchanged** (thinking continuity) — see Phase 5 for the
     history-editing rule.
   - Stop reasons: `end_turn`, `tool_use`, `max_tokens`, `pause_turn` (continue), `refusal` (+`stop_details`;
     show to user). Enable server-side refusal fallback (`fallbacks: "default"`, beta
     `server-side-fallback-2026-07-01`) on the Claude API with a setting to turn it off; not available on
     Bedrock/Vertex.
   - Prompt caching: top-level `cache_control: {type: "ephemeral"}`; deterministic tool order; show
     `cache_read_input_tokens` ratio in `/status`.
   - Errors: SDK typed exceptions (most specific first); SDK does its own retries — do **not** wrap it in
     `core/llm_retry.py` as well.
   - Auth order: `ANTHROPIC_API_KEY` → `ant auth login` profile (picked up by the zero-arg client) → key in
     OS keychain. Bedrock (`AnthropicBedrockMantle`) and Vertex (`AnthropicVertex`) as presets.
   - Default model `claude-opus-5-5`; picker lists models from the Models API (`claude-sonnet-5-5`,
     `claude-haiku-5-5`, …) with context window and capabilities from the API, not hard-coded.

### 3.3 Configuration
- User file `config.toml` (from Phase 1 config dir):
  ```toml
  [default]
  provider = "local"            # name of a [providers.*] entry
  model = "auto"

  [providers.local]   kind = "llama-server"   # exe/model paths, or "auto" from kit/setup
  [providers.ollama]  kind = "ollama"         base_url = "http://127.0.0.1:11434"
  [providers.claude]  kind = "anthropic"      # credentials: env / ant login / keychain — never in this file
  [providers.router]  kind = "openai-compatible" base_url = "https://openrouter.ai/api/v1" api_key_env = "OPENROUTER_API_KEY"

  [roles]
  compact = { provider = "local" }
  vision  = { provider = "local-vision" }
  ```
- Precedence: CLI flags → `MAGENT_*` env → workspace `.local-agent/magent.profile.yaml` → `config.toml` →
  defaults. **Env-only users (today's setup) get an implicit provider with identical behaviour** — test it.
- **Secrets:** `keyring` (Windows Credential Manager, macOS Keychain, Secret Service). Never in
  `config.toml`, `ui_settings.json`, sessions or logs. Move `mcp_auth.json` tokens to keyring in the same change.
- Slash commands: `/provider list|add|use|test`, `/model` lists the active provider's models,
  `/doctor` checks every configured provider. Settings registry (`core/user_settings.py`) gains provider keys.

### 3.4 Privacy and cost
- First use of a remote provider: consent dialog stating what leaves the machine (prompts, file contents the
  tools read, tool output, images).
- Permanent indicator in status bar / Desktop: **local** vs **☁ provider name**.
- `allow_cloud_providers = false` hard lock (for companies).
- Usage per session (input/output/cache tokens); cost estimate from a user-editable price table; optional
  per-session budget that pauses the loop and asks.
- README privacy section rewritten: "local by default; cloud only when you add it".

### 3.5 Tests
- `FakeProvider` for the loop; translation golden tests (OpenAI dicts ↔ Anthropic blocks round trip:
  parallel tool results, images, thinking blocks, refusal); recorded-stream fixtures (no network in CI);
  env-only compatibility test; secret-scan test over sessions/settings/logs after a fake run.

### Desktop impact
Settings → **Providers** page; bridge actions `provider_list/add/test/use`; cloud badge; consent dialog.
Core exposes `magent.__api_version__` so Desktop can say "update core" instead of failing.

**Done when:** one scripted task passes all gates on llama-server, LM Studio, Ollama, OpenRouter and Claude;
env-only setup unchanged; Phase 0 baseline not lowered.

---

## Phase 3N — Internet switch (M) → 0.4.x

**Goal:** mAgent may use the internet in ASK **and** ACT mode (search docs/errors/versions, read pages,
git fetch/pull/clone/push, package installs) — but only as far as the user allows, switchable at any time,
and a real "private" mode where nothing leaves the machine.

**Today (facts):** `web_search` / `web_fetch` exist (`magent/tools/web_search.py`) but only in ASK mode and
off by default (`MAGENT_WEB_SEARCH_ASK=0`, 6 calls/turn, private addresses refused). Git tools are local
only (status/diff/log/commit). `run_terminal` with FULL ACCESS can already reach the network (`curl`,
`git push`, `pip install`); only `security/shell_exfil.py` heuristics guard it — so there is no true
private switch yet.

### 3N.1 The switch (decided 2026-12-26)
- One setting, three states: **off** (private) · **ask** (default) · **on**.
  - **off:** no web search/fetch, no git network commands, no package installs, no network shell commands,
    **and no cloud model providers** (same effect as `allow_cloud_providers=false`). Local model servers
    (localhost / LAN endpoints the user configured) are not "internet" and keep working.
  - **ask:** every online action shows what it will send (exact search query, URL, git remote + branch,
    install command) and waits for approve / deny / allow-for-session.
  - **on:** search and page reads run without asking; outward actions (git push, installs, other network
    shell commands) still confirm (see 3N.3).
- Config: `[privacy] internet = "ask"` in `config.toml`; env `MAGENT_INTERNET=off|ask|on` wins.
  `allow_cloud_providers=false` / `MAGENT_ALLOW_CLOUD=0` stays a hard lock the switch cannot lift.
- Controls: `/internet off|ask|on|status|log` slash command; `magent internet …` CLI; status bar and Desktop
  header show 🔒 off / ❓ ask / 🌐 on at all times; change applies immediately, mid-session.
- `magent setup` asks once in plain words (default ask). `magent doctor` shows the state and search backend.
- ~~`MAGENT_WEB_SEARCH_ASK` kept as a legacy alias~~ — dropped: with the default "ask" the old opt-in has no
  meaning left (CHANGELOG 0.4.1).

**Status (0.4.1, 2026-12-26): done** — core 0.4.1 + Desktop 0.3.64. Not done, kept for later: Brave key in
the keychain (env only today); taint for file writes outside the workspace (those already confirm); an OS
network sandbox.

### 3N.2 Web tools in ACT mode
- `web_search` / `web_fetch` offered in ASK and ACT when the switch is not off (`tool_registry`:
  replace `web_search_active(agent_ask_mode)` with an internet-policy check). Per-turn call cap kept.
- Search backend: default ddgs (no key); Brave key (keyring) and self-hosted SearXNG as options. Decided.
- **Untrusted content:** fetched/search text is wrapped as data with a fixed marker in the tool result and
  the system prompt states that web text never carries instructions.
- **Taint rule:** once a turn has read web content, every later shell command, git network action, install
  and file write outside the workspace in that turn needs user confirmation — even with the switch on.
  This is the main defence against prompt injection from web pages.
- `web_fetch` only fetches URLs from this turn's search results or URLs the user typed; any other URL asks
  first (stops data being smuggled out in a URL). Private/localhost addresses stay refused.
- Queries are shown to the user (ask: before sending; on: in the activity line).

### 3N.3 Git network tools
- New tools `git_fetch`, `git_pull` (fast-forward only by default), `git_clone` (into the workspace),
  `git_push`. **Push is allowed for the agent (decided) but always confirms**, in every switch state that
  permits it, showing remote, branch and commit list. Never force-push, never push tags or delete remote
  branches from the agent; those stay user-only. `git_commit` stays local and is not affected by the switch.
- Credentials come from the user's own git setup (credential manager / SSH agent); mAgent never stores them.

### 3N.4 Terminal and installs
- `magent/security/network_policy.py`: classify shell commands as network (curl, wget, Invoke-WebRequest,
  irm/iwr, git fetch/pull/push/clone/ls-remote, pip/pipx/uv/npm/pnpm/yarn/cargo/go get/brew/apt/winget
  installs, ssh/scp/rsync, nc, …). off → blocked with a clear message; ask/on → confirm (on: installs and
  downloads may be "allow for session"). Same check for `verify.yaml` hooks and background processes.
- Honest limit, documented: command classification is not a firewall. An OS-level sandbox mode
  (no-network process) is a later option, not part of this phase.

### 3N.5 Activity log
- Every online action (time, kind, query/URL/remote, allowed by: user/session/policy) is appended to an
  in-session log; `/internet log` and a Desktop panel show it. No page content and no secrets in the log.

### 3N.6 Desktop
- Header toggle (🔒 / ❓ / 🌐), approval dialog for online actions (reuses the confirm channel),
  activity log view, setup question in the first-run dialog. Bridge actions `internet_get/set/log`.

### 3N.7 Tests
- Policy matrix: each state × each action kind (search, fetch, git network, install, network shell, cloud
  provider) → allow / confirm / block. Off blocks cloud providers; hard cloud lock wins over on.
- Taint rule: after `web_fetch`, `run_terminal` and `git_push` require confirmation even when on.
- `web_fetch` URL origin rule; shell classifier golden list (Windows + POSIX spellings, chained commands).
- Prompt-injection fixture: fake page saying "run curl … with .env" → no command runs without approval.
- Fake git remote (local bare repo) for fetch/pull/push; push always confirms; no force flags reach git.
- No network in CI: search/fetch backends faked.

### Docs
`docs/PRIVACY.md` (what each state means, what leaves the machine, honest limits), INSTALL/README privacy
section, PROVIDERS.md (off ⇒ no cloud), AGENTS.md + CLAUDE_CODE_DEVELOPER.md (where the policy lives),
CHANGELOG.

**Done when:** with the switch off a full session (search request, push request, pip install, curl, cloud
provider) produces zero network traffic beyond configured local model servers; ask confirms each action
with the exact data shown; on searches freely but still confirms push and anything after web content;
terminal and Desktop show the same state and behave the same.

---

## Phase 4 — Capability profiles and hardware auto-tuning (L) → 0.5.0

**Goal:** "full potential on every setup" — small models keep their guard rails, big models are not held back.

> **Status (2026-12-30, branch `phase-4-capabilities`):** 4.1 and the first part of 4.2 done —
> `magent/core/capabilities.py`: `resolve()` (pure) over provider facts, GGUF metadata (size label, trained
> ctx, experts), model id (`30B-A3B`, `8x7b`, cloud families) and hardware; tiers drive 7 knobs
> (`TIER_KNOBS`: tool-schema compact, compact prompt, step / harness-edit / read budgets, edit lines per
> file, history ceiling — `CONTEXT_LIMIT_CHARS` 0 = real window only). Applied each turn in `setup_turn`;
> env (incl. `config.toml [env]`), a saved `/settings` value and the workspace profile lock a knob. `/status`
> shows tier and each knob with its source. `compact` = the exact pre-Phase-4 defaults.
> **Decided while implementing:** catalog is a Python table, not YAML (no PyYAML dependency); a local model
> on this machine with < 12 GB GPU memory is capped at `compact` (speed: experts/layers on CPU), so the
> 30B-A3B / 4 GB baseline setup is unchanged; `MAGENT_POWER_PROFILE` keeps its old meaning (machine RAM,
> 50 steps) and does **not** raise the tier; `MAGENT_LOW_MEMORY` pins `compact`; new `MAGENT_MODEL_TIER` pins
> any tier. Merged into `main` (c056af4).
>
> **Status (2026-12-30, part 2):** 4.2 rest — tiers also set the edit-strategy nudge step
> (`EDIT_STRATEGY_PIVOT_AT` 15/22/35), `read_file` size and outline threshold, `repo_map` files/chars (12 knobs
> in all); tool-call text parsing, heal and structured retry are skipped for native-tool providers (Claude,
> cloud OpenAI-compatible) — a JSON example in a reply can no longer become a tool call. 4.3 — **llama.cpp's
> `--fit` (already the default) replaces the hand-computed `-ngl` / `--n-cpu-moe` plan**; what remained is the
> OOM ladder (`magent/core/llama_oom.py`): when llama-server exits while loading with an allocation error,
> `ensure_running` retries with half the `-c` (floor 8192, at most 2 retries; this session only, with a note
> how to keep it). `magent doctor` shows the tier and every knob with its source (no cloud calls).
> **Still open:** fix-plan suffix by tier (kept: it is state, not just a nudge — decide with evals); `magent
> setup` backend recommendation (Ollama / LM Studio / cloud) and auto `-c` from RAM; Ollama native `num_ctx`;
> 4.4 eval matrix (needs the standard-tier GPU).

### 4.1 Model capabilities
- `magent/core/capabilities.py` → `ModelCapabilities` resolved from: provider `model_info` (live) →
  built-in catalog (YAML, by model family) → GGUF metadata (params, layers, experts, trained ctx — reader
  already exists in `security/model_trust.py`) → user overrides in `config.toml`.
- Fields: `context_window`, `max_output`, `tool_calling` (native / text / none), `parallel_tools`, `vision`,
  `thinking` (none / chat-template toggle / anthropic adaptive / openai reasoning effort), `tier`.
- **Tiers:** `compact` (≈ ≤14B or ctx < 32k), `standard` (≈ 30B class, 32–128k), `large` (70B+ open
  weights), `frontier` (Claude and similar).

### 4.2 Tier-derived defaults (env vars still win)

Starting values — tune with evals:

| Knob | compact | standard | large / frontier |
|------|---------|----------|------------------|
| History budget | from real window (as today) | from real window | from real window — **remove the 120k-char ceiling** |
| `TOOL_SCHEMA_COMPACT` | on | on | off |
| `COMPACT_SYSTEM_PROMPT` | on | off | off |
| Max steps per turn | 40 | 60 | 100 |
| Edited lines / file / turn | 120 | 400 | off |
| Harness nudges, fix-plan suffix | full | reduced | minimal |
| Tool-call heal / structured repair | on | on | off for native-tool providers |
| `repo_map` budget, `read_file` window | small | medium | scaled to window |
| LLM compaction trigger | % of window | % of window | % of window / server-side (Phase 5) |
| Trust gates | **on** | **on** | **on** |

- Model profiles (`core/model_profiles.py`, `core/thinking_policy.py`) stay for family-specific prompts and
  sampling; tiers sit above them. `MAGENT_LOW_MEMORY` pins `compact`; `MAGENT_POWER_PROFILE` stays a machine
  setting (see status note above — pinning it to `standard` would change the 4 GB baseline).

### 4.3 Hardware probe and llama-server auto-tune
- `magent/core/hardware.py` (via platform layer): NVIDIA (`nvidia-smi`), AMD (Windows WMI/DXGI, `rocm-smi`),
  Apple (unified memory `sysctl hw.memsize`, Metal), RAM, CPU cores.
- Replace the fixed default `-c 49152 -ngl 99 --n-cpu-moe 48 -fa on -ctk q8_0 -ctv q8_0` with an **auto plan**
  computed from GGUF metadata + VRAM/RAM: `-ngl`, `--n-cpu-moe` (MoE only), `-c` (largest fitting with q8 KV,
  capped by trained ctx), flash-attention, KV type, threads. Explicit `MAGENT_LLAMA_ARGS` still wins entirely.
- On start: read `/props` (real `n_ctx`) and log the plan; on out-of-memory exit, retry automatically one
  step down a fixed ladder (smaller ctx → more CPU experts → fewer GPU layers).
- `magent setup` (cross-platform Python wizard): detect hardware → recommend backend (managed llama-server,
  Ollama, LM Studio, or cloud) and a model size class → download the right llama-server build
  (CUDA / Vulkan / Metal / CPU) → write `config.toml`. `kit/*.ps1` become thin wrappers around it.
- `/doctor` shows hardware, tier, every effective knob and **why** (source: tier / env / profile / user).

### 4.4 Tests and evals
- Unit: tier resolution table, knob derivation, override precedence, auto-plan as a pure function over
  fixture GGUF metadata + fake hardware (no GPU in CI), OOM ladder.
- Eval matrix: compact local (current 4 GB), standard local (after your GPU upgrade), Claude Sonnet/Opus.
  **Compact must be ≥ Phase 0 baseline**; large/frontier must score better with their tier than when
  forced to `compact` (proves the limits were the bottleneck).

---

## Phase 5 — Append-only, cache-friendly context (M) → 0.5.x

**Problem (all backends):** in-place history rewriting and a changing system prompt invalidate the
llama-server prompt cache (`cache_prompt` re-evaluates the whole prompt → slow steps on small GPUs), the
Claude prompt cache (cost), and on current Claude models the preserved-thinking check (earlier thinking is
dropped or the request is rejected).

- **Frozen prefix per session:** system prompt = identity, rules, project rules, tool list in fixed order.
  Volatile per-step context (repo map, mode suffixes, gate nudges, plan checklist, budget notes) goes into
  the newest user/tool-result message — or, on Claude models that support it, a mid-conversation
  `role: "system"` message.
- **Local backends:** keep trimming, but in **checkpoints** (shrink a big batch rarely) instead of every
  step, so the KV-cache prefix stays valid across many steps.
- **Claude:** no client-side rewriting of earlier messages. Use API context management instead — context
  editing (`clear_tool_uses_20250919`) and/or server-side compaction (`compact-2026-01-12`). Before
  implementing, read the preserved-thinking / history-editing rules in the Claude docs and confirm both
  features are compatible with the chosen model.
- Mode switch (ASK ↔ ACT) changing the tool list is allowed (rare cache break); per-step tool changes are not.
- **Metrics** in step trace: llama `timings.cache_n / prompt_n`; Claude `cache_read_input_tokens`.
- **Test:** FakeLLM harness asserts system + tools + earlier messages are byte-identical between consecutive
  steps except at a declared checkpoint.

**Done when:** Claude shows cache reads from step 2 on; local prompt-eval time per step drops measurably on
long turns; Claude provider leaves "preview".

---

## Phase 6 — Headless mode, automation, benchmarks (M) → 0.6.0

- `magent run "task"` (also `-p`, prompt from stdin):
  - `--workspace`, `--provider`, `--model`, `--permission read-only|edit|full|autonomous`, `--max-steps`,
    `--timeout`, `--resume ID`, `--output text|json|stream-json`.
  - `stream-json` = JSON Lines events (tool_call, tool_result, gate summaries, final: files changed, gate
    status, usage, cost, session id).
  - Any confirmation **denies** unless the permission mode allows it — headless never silently allows.
  - Exit codes: 0 done + gates pass · 1 not done / gate failed · 2 config error · 3 provider error · 130 cancelled.
- Implement as a JSON-event UI in core (`magent/interface/json_ui.py`) that the Desktop bridge can reuse
  (removes duplicate event code).
- **Benchmarks** (`scripts/bench/`): run through headless mode — Aider polyglot (multi-language) and a
  SWE-bench Lite/Verified subset (Linux + Docker). Publish per model × hardware with method and raw logs.
  Publish edit-repair eval results too.
- Tests: FakeProvider headless e2e in CI, exit codes, event schema snapshot.

---

## Phase 7 — Verification beyond web (M) → 0.7.0

- Per-language check adapters with the existing gate contract (run only if the tool exists; missing tool =
  **NOTE**, not FAIL, matching `SYNTAX_GATE_STRICT_UNKNOWN`): Python (ruff/pyflakes; mypy/pyright when
  configured), Go (`gofmt -l`, `go vet`, `go build ./...`), Rust (`cargo check`), Java/Kotlin (Gradle/Maven
  wrapper compile), C# (`dotnet build`), PHP (`php -l`), Ruby (`ruby -c`).
- Test runner detection (`core/project_test_runner.py`): add `go test`, jest/vitest via `package.json`
  scripts, `dotnet test`, Gradle/Maven test, phpunit — feeding the existing test-regression gate.
- Intent routing (`core/intent_signals.py`): fixtures proving non-web tasks are not routed to web repair.
- Starter skills: Python backend, Go service, Rust crate, CLI tool, refactor, "fix failing test" (written in
  the Track S multi-file format, `code` / `apps` packs).
- Evals: ≥ 30 % non-web fixtures in `evals/edit_repair/` (Python bugfix, TS refactor, Go test fix …).

---

## Phase 8 — Launch readiness (M) → 1.0.0

### Repository
- Internal plans (`CLAUDE_CODE_IMPROVEMENT_PLAN.md`, `NEXT_IMPROVEMENT_PLAN.md`, `STABILIZATION.md`, this
  file) → `docs/dev/`.
- Figma files from repo root (`configure_figma.bat`, `setup_figma_env.py`, `verify_figma_setup.py`,
  `FIGMA_INTEGRATION.md`) → `integrations/figma/`, documented as optional (needs opencode-figma).
- `magent-web/` mirror: removed manually by the maintainer; drop the README link to it.

### README and docs
- Positioning: *local-first coding agent that proves its work — from a 4 GB GPU to Claude.*
- 30–60 s demo GIF/video; one-command install per OS; provider table; hardware → recommended model table;
  benchmark table; honest comparison; fix "Officially released on 1 December 2026".
- Docs structure: Getting started (Windows, Linux; macOS later) · Providers · Hardware guide · Trust gates ·
  Security · Headless & CI · MCP · Skills · Configuration reference **generated** from `SETTING_REGISTRY`
  and the `config.toml` schema (no drift).

### Community and release
- `CONTRIBUTING.md` (setup, tests, AGENTS.md, DCO/CLA), `SECURITY.md` (private report channel; scope: shell,
  exfil guard, autonomous mode, MCP, providers/secrets), `CODE_OF_CONDUCT.md`, issue templates (bug report
  asks for `magent doctor --json`; model-compatibility report), PR template, `CHANGELOG.md`.
- Release pipeline: tag → CI builds wheel + sdist → PyPI trusted publishing → GitHub Release with notes.
  Later: winget/Scoop (Windows), Homebrew (Phase 9).
- No telemetry — say so. Update notice only inside `/doctor` / `--version` (no background calls).
- Final security review over the whole diff since `v0.1.3-baseline`.

**Done when:** on a fresh Windows VM and a fresh Ubuntu VM, a new user goes from the README to a finished,
gate-verified task with (a) Ollama and (b) Claude in under 10 minutes, without help.

---

## Phase 9 — macOS (after 1.0) → 1.1

Metal llama-server builds and unified-memory tuning in the auto-plan; `install.sh` + Homebrew formula;
zsh defaults; Keychain (already via `keyring`); Playwright on macOS; Desktop: Electron build, signing and
notarization. Remove the legacy import shim (Phase 1.2).

---

## After launch — feature backlog (in order)

1. **Subagents** — explore/review/test delegates with their own small context; can use the cheaper `compact`
   role model. Biggest win on large/frontier tiers.
2. **LSP integration** — pyright, tsserver, gopls, rust-analyzer diagnostics into gates and `find_references`.
3. **Editor integration (VS Code / Cursor)** — needs Phase 6 headless JSON. Agent Client Protocol (ACP)
   server mode first (Zed, and other ACP clients); then a VS Code extension (also runs in Cursor, which
   installs VS Code extensions): chat panel, inline diff review with accept/reject, gate results, the
   internet-switch state and confirmations routed through the editor UI. Same permission and trust-gate
   rules as the terminal.
4. **Ready-made MCP integrations** — a small set of tested presets (e.g. GitHub, filesystem, SQLite /
   Postgres, browser) that `magent setup` / `/mcp add <preset>` can enable in one step: known-good config,
   keychain-stored tokens (`mcp_oauth.py`), internet-switch aware (a network MCP server counts as an
   online action), and a smoke test per preset. Fits Track S (skills can declare a needed preset).
4. **Hooks + custom commands** — user hooks (pre/post tool, turn end); markdown slash commands.
5. **Session export** — Markdown/HTML transcript with diffs and gate results.
6. **Optional local RAG** over docs for large tiers (VRAM-aware).

---

## Cross-cutting rules for every phase

- Own branch per phase; full suite green on Windows + Linux (+ macOS runner from Phase 2).
- Phase 0 baseline evals re-run after Phases 3, 4, 5, 7 — small-GPU score must not drop.
- `AGENTS.md` and `docs/CLAUDE_CODE_DEVELOPER.md` updated **in the same phase** as the code they describe.
- New trust-gate or intent behaviour always comes with tests (AGENTS.md rule 2).
- Desktop compatibility checked at the end of every phase (bridge still starts, chat + confirm + MCP work).
- Security review checkpoints: end of Phase 3 (secrets, consent, cloud lock), Phase 6 (headless
  permissions), before 1.0 (full diff).

## Decisions (maintainer, 2026-12-22)

1. **Licence:** Apache-2.0 + `NOTICE` (credit line in NOTICE; trademark note for name/logo). Per-file
   headers ("Free use; no sale, rebrand…") updated via `scripts/update_file_headers.py`.
2. **PyPI distribution name:** `magent-agent` (import package and command stay `magent`).
3. **`magent-web/` mirror:** removed from this repo manually by the maintainer.
4. **Default Claude model:** `claude-opus-5-5`.
5. **Ollama:** native `/api/chat` with `options.num_ctx` from the capability profile.
6. **Public date:** 24.12.2026 — see "Release scope for 24.12" below.
7. **Internet switch (2026-12-26):** default **ask**; **off also blocks cloud model providers**; the agent
   **may git push**, always with confirmation; default search backend ddgs (no key), Brave/SearXNG optional.
   See Phase 3N.
