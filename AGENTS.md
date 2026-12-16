# mAgent — guidance for Claude Code and other coding agents

**Read this first when changing the mAgent repository** (not when using mAgent to edit a random user project).

## Canonical developer reference

Full architecture, modules, tools, gates, config, evals, and “where to edit” maps:

**[docs/CLAUDE_CODE_DEVELOPER.md](docs/CLAUDE_CODE_DEVELOPER.md)**

## Quick orientation

| Topic | Location |
|--------|----------|
| Agent loop & `AgentSession` | `core/execution_loop.py` |
| Turn setup, modes, user suffixes | `core/turn_setup.py`, `core/turn_mode.py`, `core/agent_mode.py` |
| Tool schemas & dispatch | `core/tool_registry.py` → `tools/*` |
| Completion trust gates | `core/turn_end_gates.py`, `core/turn_gates.py` |
| Harness EDIT/EXPLORE & step budget | `core/harness_mode.py`, `core/turn_budget.py`, `config.py` |
| Intent routing (read vs edit vs web repair) | `core/intent_signals.py` |
| System prompt | `core/conversation.py` |
| Slash commands | `interface/commands.py` |
| Textual UI | `interface/textual_app.py` |
| CLI entry | `main.py`, `core/startup.py` |
| Config & env | `config.py`, `core/user_settings.py` (`SETTING_REGISTRY`) |
| Tests | `tests/`, `python -m unittest discover -s tests` |
| Edit-repair evals | `evals/edit_repair/`, `scripts/run_edit_evals.py` |

## Workspace vs install directory

- **This repo** (`magent/`) is the agent *product* source.
- **User workspace** is whatever folder the user runs `magent` from (`-w` or `MAGENT_START_DIR`). Agent state for that run often lives under **install** `magent/.local-agent/` (sessions), while **project** data lives under `<workspace>/.local-agent/` (memory, skills, verify yaml).

## Related repos

- **mAgent Desktop** ([magent-desktop](https://github.com/mmilde-tech/magent-desktop)): Electron + Python bridge; loads this core via `MAGENT_CORE_PATH`. See [docs/DESKTOP_EDITION.md](docs/DESKTOP_EDITION.md).

## Conventions when you patch

1. Prefer minimal diffs; match existing style in the file you touch.
2. Trust gates and intent heuristics are security/UX critical — add or update tests in `tests/`.
3. Do not commit `evals/edit_repair/baselines/` scores or local `.local-agent/` session noise.
4. Run targeted tests: `python -m unittest tests.test_<area> -v`. Dev deps: `pip install -r requirements.txt -r requirements-dev.txt`; check with `python scripts/check_test_env.py`.