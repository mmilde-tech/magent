<!--
  Copyright (c) 2026 M.Milde <m.milde@gmail.com>
  mAgent — local coding agent
  SPDX-License-Identifier: Apache-2.0 — See LICENSE and NOTICE.
-->

# Configuration reference

Most people never need this page: mAgent works with its defaults, and the common options are in **`/settings`** inside the app. Environment variables (`MAGENT_*`) override the defaults below.

## Defaults in `magent/config.py`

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

**Environment (primary):** `MAGENT_LLAMA_SERVER` + `MAGENT_LLAMA_MODEL` (coder), `MAGENT_VISION_LLAMA_MODEL` (+ optional `MAGENT_VISION_MMPROJ`, `MAGENT_VISION_LLAMA_ARGS`), `MAGENT_LLAMA_ARGS`, `MAGENT_LLM_MAX_TOKENS` (longest single reply, default `16384`), `MAGENT_MAX_AGENT_ITERATIONS`, `MAGENT_POWER_PROFILE`, `MAGENT_CONTEXT_LIMIT_*`, `MAGENT_SHELL_CONFIRM_EVERY=0`, optional `MAGENT_STATE_DIR` (sessions/backups/logs; default: the mAgent state folder, `%LOCALAPPDATA%\mAgent` on Windows), `MAGENT_AGENT_STATE_DIR` (whole state folder). **Security:** `MAGENT_MODEL_TRUST`, `MAGENT_MODEL_TRUST_HASH`, `MAGENT_SHELL_EXFIL_GUARD`. **MCP:** `MAGENT_MCP`, `MAGENT_MCP_CONFIRM`, `MAGENT_MCP_MAX_TOOLS` ([docs/MCP.md](MCP.md)). **UI:** `MAGENT_STREAM_VERBOSE=1`, `MAGENT_LIVE_PREVIEW_MAX_CHARS`, `MAGENT_STREAM_PREVIEW_LOG_MAX_CHARS`. **Gates:** `MAGENT_RUNTIME_VERIFY_GATE`, `MAGENT_RUNTIME_VERIFY_SKIP_UNAVAILABLE`, `MAGENT_MAX_EDIT_LINES_PER_FILE_PER_TURN` (default `120`, `0` off — caps line churn per file per turn). **Context:** `MAGENT_TOOL_SCHEMA_COMPACT` (default on), `MAGENT_TOOL_SCHEMA_MAX_DESC` (~120), `MAGENT_TOOL_SCHEMA_TOKEN_BUDGET_WARN` (doctor-style budget ~2000 est. tokens); estimate: `python scripts/prompt_token_estimate.py`.

**Environment (LM Studio fallback):** `MAGENT_LM_STUDIO_HOST`, `MAGENT_LM_STUDIO_API_KEY` — used when llama env is not set.

**Tools:** `read_file` accepts `start_line`, `end_line`, `line_numbers` for large files.

**Figma Desktop (opencode-figma):** set `MAGENT_FIGMA_ROOT` to your [opencode-figma](https://github.com/mmilde-tech/opencode-figma) clone, run `npm install` there, open Figma Desktop with a file. mAgent exposes the same `figma_*` tools as the OpenCode plugin (local CDP, no shell confirm). `/status` shows on/off. `MAGENT_FIGMA_TOOLS=0` disables. Load skill **figma-desktop** for workflow. Optional setup helpers: [`integrations/figma/`](../integrations/figma/).

More environment variables (grouped by area) are listed in [CLAUDE_CODE_DEVELOPER.md](CLAUDE_CODE_DEVELOPER.md#17-configuration).
