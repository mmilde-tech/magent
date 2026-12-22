# LLM tuning (experimental)

All flags below are **off by default** except where noted. Override with environment variables or `/settings` (persists in `ui_settings.json` in the mAgent state folder, `%LOCALAPPDATA%\mAgent` on Windows).

| Env var | Default | Meaning |
|---------|---------|---------|
| `MAGENT_LLM_HTTP_RETRIES` | `3` | Transient HTTP retries (timeout, connection reset, 5xx) |
| `MAGENT_LLM_HTTP_RETRY_BASE_SEC` | `1.5` | Exponential backoff base (seconds) |
| `MAGENT_MODEL_PROFILES` | on (`1`) | Qwen/Gemma/DeepSeek prompt add-ons + optional temperature |
| `MAGENT_ADAPTIVE_THINKING` | on (`1`) | Hybrid thinking models (Qwen4 profile, llama-server): think on the first step and after a failed tool or gate nudge; skip reasoning on routine steps. Thinking steps use temp 0.6 / top_p 0.95 |
| `MAGENT_EDIT_FILE_RELAXED` | on (`1`) | Whitespace-tolerant `edit_file` when exact match fails |
| `MAGENT_LLM_JSON_TOOLS` | **off** (`0`) | Set `strict: true` on tool schemas (LM Studio support varies) |
| `MAGENT_LLAMA_STRUCTURED_TOOLS` | **`1` if llama-server**, else `0` | `0` off · `1` parse chat · `2` repair · `3` prefer GBNF first |
| `MAGENT_LLAMA_STRUCTURED_RETRY_MAX` | `1` | Extra structured completions **per user turn** (limits latency) |
| `MAGENT_LLAMA_STRUCTURED_JSON_THEN_GRAMMAR` | on (`1`) | Level 2: try json_schema, then `grammars/tool-calls.gbnf` in the same repair |
| `MAGENT_LLAMA_TOOL_JSON_SCHEMA` | on (`1`) | Use OpenAI `response_format` json_schema when not grammar-first |
| `MAGENT_LLAMA_TOOL_GRAMMAR` | off (`0`) | Grammar-first (skip json_schema unless json-then-grammar fallback) |
| `MAGENT_TOOL_GRAMMAR_FILE` | — | Override path to custom `.gbnf` |
| `MAGENT_LLAMA_STRUCTURED_REPAIR_MAX_TOKENS` | `3072` | Cap tokens on repair-only completion (shorter than main step) |

**Latency:** Before a paid repair call, mAgent runs **inline heal** (JSON repair, arg aliases like `directory`→`path`, safe defaults for `list_directory`). `/status` shows repair budget.
| `MAGENT_SMOKE_DEV_SERVER` | **off** (`0`) | Vite/Next: `npm run dev` + Playwright probe (needs **FULL** shell + `npm` on PATH) |
| `MAGENT_SMOKE_DEV_TIMEOUT_SEC` | `50` | Wait for dev server URL before smoke |
| `MAGENT_AUDIT_LOG` | on (`1`) | JSONL audit at `magent/logs/magent-audit.jsonl` |
| `MAGENT_STREAM_VERBOSE` | on (`1`) | Fuller model text in activity log (`/verbose off` or `0` for compact) |
| `MAGENT_LIVE_PREVIEW_MAX_CHARS` | `120` | Short live line in classic UI when verbose is off |
| `MAGENT_STREAM_PREVIEW_LOG_MAX_CHARS` | (see `magent/config.py`) | Max chars buffered into Textual activity log per stream chunk |
| `MAGENT_RUNTIME_VERIFY_GATE` | on (`1`) | Turn-end `.local-agent/runtime-verify.yaml` suites |
| `MAGENT_RUNTIME_VERIFY_SKIP_UNAVAILABLE` | on (`1`) | Skip gate when Playwright missing |
| `MAGENT_LLM_CONTEXT_COMPACT` | on (`1`) | Summarize droppable turns before context drop |
| `MAGENT_LLM_CONTEXT_COMPACT_KEEP_RECENT` | `3` | Assistant+tool units kept verbatim after compact |
| `MAGENT_LLM_CONTEXT_COMPACT_MIN_UNITS` | `2` | Minimum droppable units before compact runs |
| `MAGENT_LLM_CONTEXT_COMPACT_COOLDOWN_SEC` | `90` | Min seconds between compaction calls |

## JSON tools (item 6)

`MAGENT_LLM_JSON_TOOLS=1` enables **experimental** strict function schemas in `magent/core/llm_tools_mode.py`. Some LM Studio builds/models ignore or reject this — if tool calls break, set it back to `0` or toggle **Strict tool JSON** off in `/settings`.

## Model profiles

Profiles live in `magent/core/model_profiles.py`. Add a new entry or extend `_match_key()` — no changes to `execution_loop.py` required.