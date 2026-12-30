# mAgent — guidance for Claude Code and other coding agents

**Read this first when changing the mAgent repository** (not when using mAgent to edit a random user project).

## Canonical developer reference

Full architecture, modules, tools, gates, config, evals, and “where to edit” maps:

**[docs/CLAUDE_CODE_DEVELOPER.md](docs/CLAUDE_CODE_DEVELOPER.md)**

## Quick orientation

| Topic | Location |
|--------|----------|
| Agent loop & `AgentSession` | `magent/core/execution_loop.py` |
| Turn setup, modes, user suffixes | `magent/core/turn_setup.py`, `magent/core/turn_mode.py`, `magent/core/agent_mode.py` |
| Tool schemas & dispatch | `magent/core/tool_registry.py` → `magent/tools/*` |
| Completion trust gates | `magent/core/turn_end_gates.py`, `magent/core/turn_gates.py` |
| Harness EDIT/EXPLORE & step budget | `magent/core/harness_mode.py`, `magent/core/turn_budget.py`, `magent/config.py` |
| Model tiers (budgets scale with model + hardware) | `magent/core/capabilities.py` — tests in `tests/test_capabilities.py` |
| Intent routing (read vs edit vs web repair) | `magent/core/intent_signals.py` |
| System prompt | `magent/core/conversation.py` |
| Slash commands | `magent/interface/commands.py` |
| Textual UI | `magent/interface/textual_app.py` |
| CLI entry | `magent/main.py`, `magent/core/startup.py` |
| Config & env | `magent/config.py`, `magent/core/user_settings.py` (`SETTING_REGISTRY`) |
| Install, `magent setup` / `doctor`, `config.toml` | `install.ps1`, `install.sh`, `magent/core/setup_wizard.py`, `magent/core/doctor.py`, `magent/core/user_config.py`, `magent/core/llama_install.py`, `magent/core/model_recommend.py` |
| Model providers (llama-server, LM Studio, Ollama, OpenAI-compatible, Claude incl. Bedrock/Vertex; consent, keys, roles, context sizes) | `magent/providers/`, `magent/core/provider_cli.py`, `magent/core/provider_switch.py`, [docs/PROVIDERS.md](docs/PROVIDERS.md) |
| Usage, estimated cost, session budget (`/usage`) | `magent/core/usage.py` |
| OS keychain (provider keys, MCP tokens) | `magent/security/secret_store.py`, `magent/core/mcp_oauth.py` |
| Internet switch (off/ask/on), network command classifier, git network tools | `magent/security/internet.py`, `magent/security/network_policy.py`, `magent/core/internet_gate.py`, `magent/tools/git_remote.py`, [docs/PRIVACY.md](docs/PRIVACY.md) — security critical: tests in `tests/test_internet.py` |
| OS-specific code (only here) | `magent/platform/` — guarded by `tests/test_platform_guard.py` |
| Package layout, state dirs, legacy imports | `magent/__about__.py`, `magent/cli.py`, `magent/paths.py`, `magent/_legacy_imports.py` |
| Tests | `tests/`, `python -m unittest discover -s tests` |
| Edit-repair evals | `magent/evals/edit_repair/`, `scripts/run_edit_evals.py` |

## Workspace vs install directory

- **This repo** (`magent/`) is the agent *product* source.
- **User workspace** is whatever folder the user runs `magent` from (`-w` or `MAGENT_START_DIR`). Agent state for that run (sessions, settings, MCP auth) lives in the mAgent state folder (`%LOCALAPPDATA%\mAgent` on Windows, `~/.local/state/magent` on Linux; `<install>/.local-agent` in kit mode), while **project** data lives under `<workspace>/.local-agent/` (memory, skills, verify yaml).

## Related repos

- **mAgent Desktop** ([magent-desktop](https://github.com/mmilde-tech/magent-desktop)): Electron + Python bridge; loads this core via `MAGENT_CORE_PATH`. See [docs/DESKTOP_EDITION.md](docs/DESKTOP_EDITION.md).

## Conventions when you patch

1. Prefer minimal diffs; match existing style in the file you touch.
2. Trust gates and intent heuristics are security/UX critical — add or update tests in `tests/`.
3. Do not commit `magent/evals/edit_repair/baselines/` scores or local `.local-agent/` session noise.
4. Run targeted tests: `python -m unittest tests.test_<area> -v`. Dev deps: `pip install -r requirements.txt -r requirements-dev.txt`; check with `python scripts/check_test_env.py`.