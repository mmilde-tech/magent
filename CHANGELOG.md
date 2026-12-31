# Changelog

All notable changes to mAgent are listed here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/) (0.x: minor versions may contain breaking changes).

## [Unreleased]

## [0.5.0] — 2026-12-30 — model tiers

### Added
- **Model tiers** (`magent/core/capabilities.py`): mAgent sorts the model in use into `compact`, `standard`,
  `large` or `frontier` from its size (GGUF metadata or model name), context window, provider and — for a local
  server — this machine's GPU memory. The tier sets step budgets, edit lines per file, the history ceiling
  (none on large/frontier: the real context window decides), prompt and tool-schema size, `read_file` and
  `repo_map` size and when the "start editing" nudge comes. `compact` is exactly the previous behaviour; a local
  model on less than 12 GB GPU memory stays `compact`. Values you set yourself (env, `config.toml [env]`,
  `/settings`, workspace profile) always win; `MAGENT_MODEL_TIER` pins a tier. Trust gates are on in every tier.
  `/status` and `magent doctor` show the tier and where each value came from.
- **Out-of-memory retry for llama-server**: when it stops while loading because memory ran out, mAgent starts it
  again with half the context (not below 8192, at most twice) and says which value worked.
- **The whole opencode-figma plugin** ([integrations/figma/README.md](integrations/figma/README.md)) — mAgent now
  reads the plugin's own tool list (all of it, not 25 hand-written copies), its per-request design hints and its
  skills. A Figma request is offered the core tools plus the groups that fit it (design system, logo, icons,
  campaign, illustration, effects, review …), at most 20 (`MAGENT_FIGMA_MAX_TOOLS`); `figma_call` runs any other
  plugin tool and `figma_tool_info` shows one tool's full guide. Other turns get only four small Figma tools.
- **Build your own Figma bridge**: "create a simple CLI bridge between mAgent and Figma" is a coding task — no
  Figma tools, no plugin; the new `figma-bridge-build` skill gives the plugin + local WebSocket + CLI recipe.
  "Use my bridge …" then runs that bridge instead of the plugin.

### Changed
- Claude and cloud OpenAI-compatible providers: mAgent no longer runs its local tool-call repair (text parsing,
  heal, structured retry) on their replies — a JSON example in an answer can no longer become a tool call.
  Local servers keep it.

### Fixed
- A file mAgent wrote whole with `write_file` counts as read: rewriting it later (e.g. "redesign the page") is no
  longer blocked by read-before-edit, and files created in a turn no longer fail the end-of-turn read check. A
  change on disk since that write still blocks. The `write_file` block message no longer asks for an `old_string`.
- A request to change something inside a connected app (e.g. a new Figma page) no longer ends in a workspace
  `index.html` "that matches": when the app's tools cannot make the change, mAgent says what is missing. Figma's
  desktop MCP server is marked as read-only, its remote server as closed to clients outside Figma's list.
- Figma without opencode-figma: the `figma-desktop` skill (it drives the plugin's tools) is no longer used; the
  request explains how to connect Figma's MCP server or what else can write to the canvas.
- Figma tool output is read as UTF-8 (no more `â€”`), and a failed Figma connection tells the model to report
  it instead of reading the plugin's source.

## [0.4.2] — 2026-12-28 — Anthropic skills, agent MCP setup

### Added
- **Anthropic's public skills** ([docs/SKILLS.md](docs/SKILLS.md)) — 14 skills from github.com/anthropics/skills
  (`docx`, `pdf`, `pptx`, `xlsx`, `frontend-design`, `webapp-testing`, `mcp-builder`, …) are used automatically
  when a request fits. mAgent asks first: **Yes** (this request) · **Always** (this skill from now on) · **No**
  (not this session); `/settings anthropic_skills_auto_approve` skips the question for all of them. On first use
  the skill is downloaded at a pinned commit and every file is checked against its SHA-256; internet off uses only
  skills downloaded before. `/skills` lists them and switches Always/ask.
- **The agent sets up and tests MCP connections** ([docs/MCP.md](docs/MCP.md#let-the-agent-set-it-up)). Ask
  e.g. "set up an MCP connection to Figma and check that it works": mAgent looks for the app's official server
  (web search, following the internet switch), adds it with `mcp_add_server` and proves it works with
  `mcp_test_server` — connect, list tools, browser sign-in, one test call. Offered when the request mentions MCP
  or names a configured server with a connection word.
  - Adding a server **always** asks (shows the program or URL, secret values hidden) and is refused in
    autonomous mode, ASK mode and read-only permission. A test call asks unless the tool is approved.
  - Internet switch: `npx`/`uvx`/`docker` servers count as downloads, remote servers as remote MCP — both are
    blocked when internet is off; local servers keep working.

### Fixed
- Textual UI: answering **Allow always** to the *Project tests* question no longer switches the session to FULL
  shell access; it only skips that test question from then on.

## [0.4.1] — 2026-12-26 — internet switch

### Added
- **Internet switch** — off (private) · ask (default) · on, in Ask **and** Agent mode
  ([docs/PRIVACY.md](docs/PRIVACY.md)). `/internet off|ask|on [--once]|status|log`, `magent internet …`,
  `[privacy] internet` in config.toml, `MAGENT_INTERNET`. Shown in the terminal sidebar; `magent setup` asks
  once; `magent doctor` shows it with the search backend.
  - **ask** shows the exact search words, URL, git remote + commits or command before each online action.
    An approval covers that exact action for the rest of the session (pushes always ask).
  - **on** searches, reads pages and fetches/pulls without asking; pushes, publishing, installs and other
    network commands still ask.
  - **off** blocks web tools, git network, installs and network commands, remote MCP servers and **cloud
    model providers** (requests to them are never sent). Network `verify.yaml` hooks are skipped.
- **Web search in Agent mode** (was Ask-only and off by default).
- **Git network tools** `git_fetch`, `git_pull` (fast-forward only), `git_clone`, `git_push` (offered when the
  request is about git). Push always confirms with the remote, the branch and the commit list. mAgent never
  force-pushes, never pushes tags and never deletes remote branches.
- **Prompt-injection defences:** after a turn has read web content, every later network action of that turn asks
  (even when on); `web_fetch` asks for URLs that came neither from this turn's search results nor from your
  message; page text is wrapped as untrusted data.
- Network command classifier for the terminal (`curl`, `wget`, `Invoke-WebRequest`, `ssh`, git network
  sub-commands, pip/npm/cargo/brew/winget … installs, publishing, cloud CLIs; also inside `bash -c` /
  PowerShell wrappers). It is not a firewall; limits are listed in PRIVACY.md.
- In-session **activity log** of online actions (`/internet log`), without page content or secrets.

### Changed
- The `web_search_ask` setting and `MAGENT_WEB_SEARCH_ASK` are gone; the internet switch replaces them
  (default ask: each search waits for your approval).
- AUTONOMOUS permission cannot ask, so it refuses online actions unless the switch is on. Even then it never
  pushes or publishes, and never acts after reading web content.

## [0.4.0] — 2026-12-26 — provider layer complete

### Added
- **Claude through Amazon Bedrock** (bedrock-mantle) and **Google Cloud Vertex AI**: `preset = "bedrock"` /
  `"vertex"` on an `anthropic` provider, with region / project / AWS profile; credentials from the cloud's own
  sign-in ([docs/PROVIDERS.md](docs/PROVIDERS.md#claude-through-amazon-bedrock-or-google-cloud)).
- **`/provider`** in the running session: list, `use NAME` (switches now, same one-time cloud notice, saved),
  `test [NAME]`.
- **`/usage`**: tokens per provider and model, cache reads/writes, estimated cost for cloud providers (built-in
  Claude API prices, `[prices."model"]` in config.toml for any other). Optional **session budget**
  (`[usage] session_budget_usd`, `MAGENT_SESSION_BUDGET_USD`): the agent asks before it spends more.
- **Roles** (`[roles] compact / vision`): a different provider/model for context summaries and image
  descriptions; a role that is not allowed falls back to the main provider.
- Context window of cloud models comes from the provider (Claude Models API, OpenAI-compatible `/models`
  fields) instead of the local server.
- Claude models get attached images directly (no local vision model needed).
- `__api_version__` 2 for mAgent Desktop's Providers page.

### Changed
- MCP sign-in tokens are stored in the OS keychain; `mcp_auth.json` keeps the rest (file fallback where no
  keychain exists; old files are moved over).
- Friendlier messages for "requires data sharing" (Vertex) and "credit balance is too low".

## [0.3.5] — 2026-12-26 — Claude provider

### Added
- **Claude** as a provider (`kind = "anthropic"`, [docs/PROVIDERS.md](docs/PROVIDERS.md#claude)): native Messages
  API through the official `anthropic` SDK (new dependency) — streaming, tool use with eager input streaming,
  adaptive thinking with summaries, effort per step (`MAGENT_CLAUDE_EFFORT`), prompt caching, images,
  server-side refusal fallbacks (`MAGENT_CLAUDE_FALLBACKS=0` turns them off). Default model `claude-opus-5-6`.
  Sign-in via `ant auth login`, `ANTHROPIC_API_KEY` or the OS keychain. Same trust gates as local models.
- No tool of a turn runs when the model was cut off (`max_tokens`), declined (`refusal`) or produced a tool call
  that failed the schema.

## [0.3.4] — 2026-12-26 — provider layer (part 1)

### Added
- **Providers** (`magent/providers`, [docs/PROVIDERS.md](docs/PROVIDERS.md)): besides the managed llama-server,
  use LM Studio, Ollama, or any OpenAI-compatible server (vLLM, LiteLLM) or service (OpenAI, OpenRouter, Groq,
  DeepSeek, Mistral, Together — presets) from `[providers.*]` in `config.toml`. Same trust gates for all.
- `magent provider list | use | test | key`. API keys come from an env variable or the OS keychain
  (`keyring`, new dependency) — never from config files.
- Cloud privacy: first use of a non-local provider shows what is sent and asks once (per provider and URL);
  `[privacy] allow_cloud_providers = false` or `MAGENT_ALLOW_CLOUD=0` locks cloud providers off.
- `magent doctor` shows the active provider and whether it may be used.

### Changed
- llama.cpp-only request fields (`top_k`, `repeat_penalty`, `cache_prompt`, `chat_template_kwargs`) are sent
  only to llama-server, never to other servers.
- Server address, model and llama settings are read when used (not copied at import), so a setup done inside a
  running mAgent Desktop takes effect without a restart.
- `magent setup` keeps other providers and settings in `config.toml` when it writes the local model.

### Unchanged
- Setups with only `MAGENT_LLAMA_*` / `MAGENT_LM_STUDIO_HOST` (or `magent setup`) behave exactly as before.

## [0.3.3] — 2026-12-26 — setup for mAgent Desktop

### Added
- `setup_wizard.run(argv, say=..., progress=...)`: setup output and download progress can go to a GUI
  (mAgent Desktop shows a first-run setup dialog instead of asking users to open a terminal).
- `config.reload_user_config()` re-reads `config.toml` in a running process after setup;
  `config.needs_setup()` tells front ends that no model server is configured yet.

## [0.3.2] — 2026-12-26 — one-command install

### Added
- **One-command installers**: `install.ps1` (Windows) and `install.sh` (Linux, macOS preview). They install mAgent
  into its own virtual environment (no admin rights), add the `magent` command, and run `magent setup`.
  See [docs/INSTALL.md](docs/INSTALL.md).
- **`magent setup`**: detects RAM / GPU / Apple Silicon, downloads the matching official llama.cpp build
  (CUDA, Vulkan, Metal or CPU) and a coder model that fits (Qwen2.5-Coder 3B / 7B, Qwen3-Coder-30B), verifies
  every download against its published SHA-256, resumes interrupted downloads, and writes `config.toml`.
- **`config.toml`** per user: llama-server, model and launch args without environment variables (env vars and
  `setx` values still take precedence). Never holds secrets.
- **`magent doctor`** (`--json` for bug reports): Python, config, llama-server, model, server status, optional
  tools, each with a fix.
- CI runs both installers on fresh Windows, Linux and macOS machines.

### Changed
- Default llama-server args no longer hard-code `-ngl 99 --n-cpu-moe 48` (tuned for one 4 GB GPU): llama.cpp's
  automatic fitting places layers and experts for the machine it runs on. `-fa auto` instead of `-fa on`.
  Explicit `MAGENT_LLAMA_ARGS` (or `args` in `config.toml`) still replaces the whole line.
- Packaging: SPDX licence expression (`license = "Apache-2.0"`, LICENSE + NOTICE in the wheel); eval fixtures
  packaged as data without build warnings; no `.pyc` files in the wheel.

### Fixed
- `kit/bootstrap-llama.ps1` failed on current llama.cpp releases ("latest" is now an empty marker release, and
  the CUDA pattern matched the runtime archive twice). It now takes the newest build with binaries and checks
  the SHA-256 of each file.

## [0.3.1] — 2026-12-26 — platform layer (Phase 2)

### Changed
- All OS-specific code moved into one package, `magent/platform/` (processes, ports, shells, user environment,
  clipboard, executable names). No behaviour change on Windows. A test fails if OS checks appear anywhere else.
- macOS / Linux: shell commands run in your login shell when it is zsh or bash (macOS default: zsh) as a login
  shell, so Homebrew / nvm / pyenv paths work. Projects without a venv use `python3` before `python`.
- macOS / Linux: stopping llama-server on quit finds it by port with `lsof` / `ss` (was Windows-only); on Linux
  llama-server also stops if mAgent crashes.
- Dev-server smoke (`npm run dev`) now stops the whole process tree (the real server is a child of npm).
- Clipboard image attach (`/attach`, Ctrl+Shift+V) and copy work on macOS (`pbcopy`, Pillow) and Linux
  (`wl-copy` / `xclip`); hints show the right screenshot keys for each OS.
- Playwright install hint names the Python that runs mAgent (works for venv, pipx and kits).

### Security
- Shell safety covers macOS / Linux: always blocked — `doas`, `diskutil erase…`, `csrutil`, `nvram`, `reboot`,
  `shutdown -h`, `chmod -R 777 /`, fork bombs; asks first — `chmod 777` / setuid, `chown -R`, `su`,
  `launchctl load`, `crontab`, `systemctl enable|start…`, Keychain reads, `defaults write`, shell-profile and
  `/etc/` writes; AUTONOMOUS mode refuses all of these.
- Exfil guard blocks any command that combines a credential store (`~/.ssh/`, private keys, `~/.aws/credentials`,
  `~/.config/gcloud`, `~/.kube/config`, `~/.git-credentials`, Keychain) with a network tool (`curl`, `wget`,
  `scp`, `rsync`, `nc`, `socat`, `/dev/tcp`).

### Added
- CI runs the test suite on macOS too (Windows, Linux, macOS).

## [0.3.0] — 2026-12-26 — package restructure (Phase 1)

### Changed
- All code now lives in one `magent` package (`magent/core`, `magent/tools`, `magent/config.py`, …); history
  kept with `git mv`. Start with `python -m magent` or the `magent` command; `run.bat`, `run.ps1` and the VS Code
  tasks do this already. `python main.py` no longer works.
- Distribution name is now `magent-agent` (the command and import package stay `magent`). The version lives in
  `magent/__about__.py`; `magent --version` prints it.
- mAgent's own state (sessions, settings, MCP sign-ins, model catalog, global memory) moved to a per-user folder:
  `%LOCALAPPDATA%\mAgent` on Windows, `~/.local/state/magent` on Linux. On first start the old
  `<install>/.local-agent/` files are **copied** there once (originals stay). Portable kits (`magent-kit.json`)
  keep using `<install>/.local-agent/`. `MAGENT_AGENT_STATE_DIR` overrides the folder.
- Starter skills, the tool-call grammar and the Figma bridge script moved inside the package.

### Fixed
- Terminal UI: a large paste (Windows Terminal's "longer than 5 KiB" warning → Paste anyway) now lands in the
  prompt. The warning took focus away, so the text arrived while no field was focused and was dropped.

- Skills: `debug-a-bug` and `extend-existing-app` (new `needs: code` front-matter key) are no longer picked
  in an empty workspace. A build-from-scratch request that says "fix console errors" got the bug-hunt skill.
  `do not` is no longer a `debug-a-bug` trigger (it matched instructions such as "do not stop").
- Self-edit detection (`HARNESS_PATH_PREFIXES`) and eval fixture lookup use the new `magent/` paths.

### Added (skills)
- 16 new starter skills: `browser-game`, `threejs-3d`, `excel-spreadsheet`, `word-document`, `pdf-files`,
  `powerpoint-slides`, `data-analysis`, `write-documentation`, `web-research`, `python-script`,
  `rest-api-backend`, `sql-database`, `refactor-safely`, `code-review`, `git-workflow`, `shell-script`.
  Office skills use Python libraries in a project-local venv (shell permission needed).
- Skill triggers ending in `$` match whole words only (`excel$` ≠ "excellent").

### Deprecated
- The old top-level import names (`core`, `tools`, `security`, `interface`, `memory`, `evals`, `config`) work
  only through `magent._legacy_imports.install()` or `MAGENT_LEGACY_IMPORTS=1` (mAgent Desktop calls it). They
  will be removed in 1.1.

### Added
- `platformdirs` dependency; CI job that builds the wheel, installs it in a clean venv and checks it ships only
  the `magent` package.

## [0.2.0] — 2026-12-24 — public preview

First public release.

### Changed
- **Licence: mAgent is now licensed under the Apache License 2.0** (previously *Free Use License v1.0*).
  Attribution to M.Milde is kept through the new [NOTICE](NOTICE) file, which redistributors must keep
  (Apache-2.0 §4(d)). The name and logo are not licensed (§6). Source file headers now carry
  `SPDX-License-Identifier: Apache-2.0`.
- README rewritten for non-technical users (what it is, install in 6 steps, how to use it, where to get help);
  the detailed feature list, start flags and sessions moved to [docs/FEATURES.md](docs/FEATURES.md), settings and
  environment variables to [docs/CONFIGURATION.md](docs/CONFIGURATION.md).
- Maintainer plans moved to `docs/dev/` (`STABILIZATION.md`, `NEXT_IMPROVEMENT_PLAN.md`,
  `CLAUDE_CODE_IMPROVEMENT_PLAN.md`, new `V1_LAUNCH_PLAN.md`); the setup guide links the roadmap instead.
- Optional Figma Desktop helpers moved from the repo root to `integrations/figma/`;
  `configure_figma.bat` now takes the opencode-figma folder as an argument instead of a fixed path.
- The live Figma bridge test runs only when `MAGENT_FIGMA_ROOT` points at an opencode-figma clone.
- `config.__version__` added (kept equal to `pyproject.toml` by a test); mAgent Desktop reports it as the core version (it showed `0.1.0` before).

### Added
- `CONTRIBUTING.md` (setup, checks, pull-request rules, DCO sign-off), `SECURITY.md` (private reporting,
  scope), `CODE_OF_CONDUCT.md`, this changelog, issue and pull-request templates.
- [1.0 launch plan](docs/dev/V1_LAUNCH_PLAN.md): packaging (`magent-agent` on PyPI), Windows/macOS
  platform layer, Ollama / OpenAI-compatible / Claude providers, hardware auto-tuning, headless mode.

### Removed
- The `magent-web/` promo-site mirror (the site has its own repository).

## [0.1.x] — 2026

Pre-release development. See the git history and [docs/ROADMAP.md](docs/ROADMAP.md) ("Done") for the
features built in this period.

[Unreleased]: https://github.com/mmilde-tech/magent/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/mmilde-tech/magent/releases/tag/v0.2.0
