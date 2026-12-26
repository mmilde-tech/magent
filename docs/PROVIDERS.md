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
- **Context window** is read from the Models API (`max_input_tokens`), not guessed.
- Microsoft Foundry is not supported yet.

### Claude through Amazon Bedrock or Google Cloud

Use your cloud account's billing and data boundary. Credentials come from that cloud's normal sign-in, never
from `config.toml`.

```toml
[providers.bedrock]
kind = "anthropic"
preset = "bedrock"            # Amazon Bedrock, bedrock-mantle endpoint
region = "eu-central-1"       # or AWS_REGION
# aws_profile = "work"        # optional; else AWS_* env vars / default profile / AWS_BEARER_TOKEN_BEDROCK
# model = "anthropic.claude-opus-5-5"   # default; Bedrock ids start with "anthropic."

[providers.vertex]
kind = "anthropic"
preset = "vertex"             # Claude on Google Cloud (Google managed)
project_id = "my-project"
region = "global"             # default; "us" / "eu" for multi-region
# model = "claude-opus-5-6"   # needs data sharing turned on in Model Garden; else use claude-opus-5-5
```

- Install the extra once in mAgent's environment: `pip install "anthropic[bedrock]"` or `"anthropic[vertex]"`.
  For Vertex, sign in with `gcloud auth application-default login`.
- These platforms have no model list and no server-side refusal fallback: set `model` if you want another
  than the default, and a refusal is shown as it is.
- Prices are your cloud's, not the Claude API's; `/usage` costs are a rough estimate there.

## Choosing and testing

```sh
magent provider list          # * marks the active one
magent provider use router    # make it the default (asks once for cloud providers, see below)
magent provider test          # does the active provider answer? lists its models
magent provider key router    # store the API key in the OS keychain (typed hidden)
```

`MAGENT_PROVIDER=name` selects a provider for one run. Without any `[providers.*]` entry mAgent behaves exactly as
before: `MAGENT_LLAMA_*` → managed llama-server, otherwise the server at `MAGENT_LM_STUDIO_HOST`.

**While mAgent runs:** `/provider` lists providers, `/provider use NAME` switches the running session (same
cloud notice as above) and saves the choice, `/provider test [NAME]` checks one. In **mAgent Desktop**:
Settings → **Providers** (Check / Use buttons; the header badge shows *local* or *☁ name*).

## Roles: a different model for side jobs

```toml
[roles]
compact = { provider = "local" }                               # summaries when the context gets full
vision  = { provider = "claude", model = "claude-haiku-5-5" }  # describes images for a text-only model
```

Without an entry the main provider does the job. A role whose provider is not allowed (cloud lock, no consent
yet, no key) also falls back to the main one, so a side job never sends data where you have not agreed.
Claude models read images directly, so with Claude as the main provider no vision role is needed.

## Usage and cost

`/usage` (Desktop: Settings → Providers) shows tokens per provider and model for this session, cache reads and
writes, and an **estimated** cost for cloud providers. Local providers cost $0. Prices for current Claude API
models are built in (USD per million tokens); add or override any model:

```toml
[prices."qwen/qwen3-coder"]
input = 0.30
output = 1.20
# cache_read = 0.03         # default: 10 % of input
# cache_write = 0.375       # default: 125 % of input

[usage]
session_budget_usd = 5.0    # or MAGENT_SESSION_BUDGET_USD
```

With a budget, the agent stops before the next step once the estimate passes it and asks whether to go on
(another budget's worth). Your provider's bill is what counts; the estimate can differ.

## API keys

Keys are **never** stored in `config.toml`, settings or sessions. mAgent reads them from the environment
variable named by `api_key_env` (e.g. `OPENROUTER_API_KEY`), else from the OS keychain (Windows Credential
Manager, macOS Keychain, Linux Secret Service) — `magent provider key NAME` puts it there (needs the `keyring`
package: `pip install keyring` in mAgent's environment).

Sign-in tokens of remote **MCP servers** are kept in the OS keychain too (service `mAgent-mcp`); `mcp_auth.json`
holds only the non-secret part. Where no keychain is available (some headless Linux servers) — or a token is
too long for Windows Credential Manager — the token stays in that file, readable only by you. Older files are
moved over automatically. `MAGENT_KEYRING=0` turns keychain use off.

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

**Internet switch off:** with `/internet off` (private mode) cloud providers are not used either. mAgent
refuses to switch to one, roles fall back to the main provider, and a request that would go to a cloud
provider is never sent. Local providers keep working. See [PRIVACY.md](PRIVACY.md).
