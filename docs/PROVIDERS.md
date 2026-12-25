<!--
  Copyright (c) 2026 M.Milde
  mAgent — local coding agent
  SPDX-License-Identifier: Apache-2.0 — See LICENSE and NOTICE.
-->

# Model providers

mAgent is **local by default**: `magent setup` installs llama.cpp and a model, and nothing leaves your
computer. You can add other providers — another local server, or a cloud service — in `config.toml`
(location: `magent doctor` prints it). The trust gates (read-before-edit, delivery checks, syntax/smoke checks,
shell confirmation) are the same for every provider.

| Kind | What | Local? |
|------|------|--------|
| `llama-server` | llama.cpp started by mAgent (what `magent setup` configures) | yes |
| `lmstudio` | LM Studio's local server | yes |
| `ollama` | Ollama (`http://127.0.0.1:11434`) | yes |
| `openai-compatible` | any `/v1/chat/completions` endpoint: vLLM, LiteLLM, OpenAI, OpenRouter, Groq, DeepSeek, Mistral, Together … | depends on the URL |
| `anthropic` | Claude (native Messages API, official `anthropic` SDK) | no |

## Examples

```toml
[default]
provider = "local"            # which entry below is used

[providers.local]             # written by `magent setup`
kind = "llama-server"
server = "/path/to/llama-server"
model = "/path/to/model.gguf"

[providers.ollama]
kind = "ollama"
model = "qwen2.5-coder:7b"    # `ollama list` shows names; base_url defaults to http://127.0.0.1:11434/v1

[providers.vllm]
kind = "openai-compatible"
base_url = "http://192.168.1.50:8000/v1"   # a server on your network counts as local
model = "Qwen/Qwen2.5-Coder-32B-Instruct"

[providers.router]
kind = "openai-compatible"
preset = "openrouter"         # fills base_url and api_key_env
model = "qwen/qwen3-coder"

[providers.claude]
kind = "anthropic"
# model = "claude-opus-5-6"   # default; see "Claude" below
```

Presets: `openai`, `openrouter`, `groq`, `deepseek`, `mistral`, `together`, `ollama`, `vllm`, `litellm`.
Without a preset give `base_url` (and `api_key_env` if the service needs a key). Optional `headers = { ... }`.

**Ollama note:** Ollama's default context window is small for an agent (long prompts are cut silently).
Give the model a bigger context in Ollama, e.g. `OLLAMA_CONTEXT_LENGTH=32768` before `ollama serve`, or a
Modelfile with `PARAMETER num_ctx 32768`.

## Claude

Sign in once with Anthropic's CLI — `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`
(a Claude Console account; usage is billed to that Console organization, not to a claude.ai plan). mAgent also
accepts a key stored with `magent provider key claude`. Then `magent provider use claude`.

- **Model:** default `claude-opus-5-6`. It needs 30-day data retention on your Console organization; with zero
  data retention set `model = "claude-opus-5-5"`. Any model from `magent provider test claude` works.
- **Thinking and effort:** adaptive thinking with summaries shown while it works. Effort is set per step —
  `high` for planning and fixing, `medium` for routine edit steps. Override with `MAGENT_CLAUDE_EFFORT`
  (`low`, `medium`, `high`, `xhigh`, `max`).
- **Refusals:** if Claude declines a request, the API retries it on a fallback model by itself (server-side
  fallbacks). Turn this off with `MAGENT_CLAUDE_FALLBACKS=0`. A refusal that remains is shown, and no tool of
  that turn runs.
- **Output size:** `MAGENT_CLAUDE_MAX_TOKENS` (default 64000 per step).
- Prompt caching is on. Earlier thinking is not replayed yet, because mAgent shortens old history to fit
  local models (planned: append-only history for cloud models).
- Amazon Bedrock / Google Vertex AI / Microsoft Foundry are not supported yet.

## Choosing and testing

```sh
magent provider list          # * marks the active one
magent provider use router    # make it the default (asks once for cloud providers, see below)
magent provider test          # does the active provider answer? lists its models
magent provider key router    # store the API key in the OS keychain (typed hidden)
```

`MAGENT_PROVIDER=name` selects a provider for one run. Without any `[providers.*]` entry mAgent behaves exactly as
before: `MAGENT_LLAMA_*` → managed llama-server, otherwise the server at `MAGENT_LM_STUDIO_HOST`.

## API keys

Keys are **never** stored in `config.toml`, settings or sessions. mAgent reads them from the environment
variable named by `api_key_env` (e.g. `OPENROUTER_API_KEY`), else from the OS keychain (Windows Credential
Manager, macOS Keychain, Linux Secret Service) — `magent provider key NAME` puts it there (needs the `keyring`
package: `pip install keyring` in mAgent's environment).

## Privacy: cloud providers

The first time you choose a provider that is not on your computer or local network, mAgent shows what will be
sent — your messages, the system prompt, the contents of files the agent reads, command output, and attached
images — and asks you to confirm. The confirmation is remembered per provider and address; if the address
changes, you are asked again.

**Company lock:** add to `config.toml`

```toml
[privacy]
allow_cloud_providers = false
```

(or set `MAGENT_ALLOW_CLOUD=0`) and mAgent refuses every provider that is not local.
