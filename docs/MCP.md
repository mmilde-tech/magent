# MCP (Model Context Protocol) in mAgent

MCP servers connect mAgent to other apps and services (issue trackers, databases, design tools, browsers, …). Their tools become available to the agent next to its own file tools.

Nothing runs until you add a server. Adding a **remote** server sends data to that service when its tools are used — the model itself stays local.

## Add a server

**Desktop:** Settings → **MCP** → *Add server* (form, or paste JSON from Cursor / Claude Code).

**Terminal:**

```text
/mcp add linear https://mcp.linear.app/mcp
/mcp login linear

/mcp add memory -- npx -y @modelcontextprotocol/server-memory
/mcp add api https://example.com/mcp --header "Authorization: Bearer ${API_TOKEN}"
/mcp add db --project --env "DB_URL=${DB_URL}" -- uvx some-db-server
```

| Command | Effect |
|---------|--------|
| `/mcp` | List servers, status, errors |
| `/mcp add <name> <url>` · `/mcp add <name> -- <command> …` | Add (options `--project`, `--env`, `--header`, `--transport http\|sse`) |
| `/mcp add-json [--project] <name> {…}` | Add from a JSON definition |
| `/mcp tools <name>` | List tools |
| `/mcp enable\|disable <name> [tool]` | Switch a server or one tool |
| `/mcp approve\|unapprove <name> <tool>` | Let a tool run without asking |
| `/mcp login\|logout <name>` | Browser sign-in (OAuth) |
| `/mcp reconnect <name>` · `/mcp remove <name>` | Restart / delete |

## Let the agent set it up

In Agent mode (ACT, edit permission) just ask, for example *"set up an MCP connection to Figma and test it"*. mAgent then:

1. checks `mcp_status` for a server that already exists;
2. looks up the app's official MCP server with web search — following the [internet switch](PRIVACY.md): *ask* shows each search first, *off* means it uses what it knows or asks you for the URL/command;
3. adds it with **`mcp_add_server`** — you always confirm the exact program or URL (secret values are hidden in the dialog). Tokens are never invented: the agent writes `${ENV_VAR}` references and tells you what to set, or uses browser sign-in;
4. proves it works with **`mcp_test_server`**: connects, lists the tools, opens browser sign-in when the server needs it (then waits up to 3 minutes for you), and makes one test call with a harmless tool (asks first unless the tool is approved). On an error it gets a hint (program missing, variable not set, wrong URL, rejected token, app not running), fixes the definition and tests again.

The new tools are available to the model from the next message on. Steps outside mAgent — installing Node.js or uv, switching on a desktop app's MCP server, creating an API token — are explained to you, not done silently.

These two tools are offered when your message mentions MCP or names a configured server together with a word like *connect*, *test* or *sign in*. In ASK mode or read-only permission only checking is possible; autonomous mode never adds servers.

## Config files

Both scopes use the common `mcpServers` JSON:

| Scope | File |
|-------|------|
| User (all projects) | `<magent>/.local-agent/mcp_servers.json` |
| Project | `<workspace>/.local-agent/mcp.json`, then `mcp.json` |
| Project, read but never changed | `.mcp.json` (Claude Code), `.cursor/mcp.json` (Cursor) |

When a name is defined twice, the project definition wins.

```json
{
  "mcpServers": {
    "memory": { "command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory"] },
    "linear": { "url": "https://mcp.linear.app/mcp" }
  }
}
```

| Field | Meaning |
|-------|---------|
| `command`, `args`, `env`, `cwd` | Local (stdio) server; `cwd` defaults to the workspace |
| `url`, `headers` | Remote server |
| `type` | `http` or `sse`; without it mAgent tries streamable HTTP, then legacy SSE |
| `oauth` | Only for providers without automatic registration: `clientId`, `clientSecret`, `callbackPort`, `scope` |
| `disabled` | Keep the definition but do not start it |
| `disabledTools` | Tools the model does not get |
| `autoApprove` | Tools that run without a confirm dialog |
| `timeoutSec` | Per-call timeout (10–300, default 60) |

Values may use `${VAR}`, `${VAR:-default}`, `${env:VAR}`, `${workspaceFolder}`, `${userHome}`. Prefer them over writing secrets into a file that is committed.

## Safety

- **Project servers need your approval.** A cloned repository can contain an MCP file that starts programs. Such a server stays off until you enable it, and asks again if its definition changes.
- **Every call asks first**, unless the tool is in `autoApprove`.
- **ASK mode and read-only permission** offer only tools the server marks as read-only.
- Sign-in tokens are stored unencrypted in `<magent>/.local-agent/mcp_auth.json` (gitignored). The agent's file tools never open that file, even in a folder you allowed; a shell command you allow still could.

| Setting | Env | Default |
|---------|-----|---------|
| `/settings mcp_enabled` | `MAGENT_MCP` | on |
| `/settings mcp_confirm` | `MAGENT_MCP_CONFIRM` | on |
| — | `MAGENT_MCP_AUTO_APPROVE_ALL` | `0` (not recommended) |
| — | `MAGENT_MCP_MAX_TOOLS` | `32` |
| — | `MAGENT_MCP_STARTUP_WAIT_SEC` | `15` |

A workspace profile (`.local-agent/magent.profile.yaml`, `mcp.enabled` / `mcp.confirm`) overrides the settings; env wins over both.

## Limits

- Each tool costs context. At most 32 are offered to the model — switch off the ones you do not need, especially with a small context window.
- Results are cut at about 24k characters; images are not passed to the coder model.
- Tools only: MCP prompts, resources, sampling, and elicitation are not supported.
- A server still starting after 15 s is skipped for that turn and is available in the next one.
- A request that names a connected app and asks for a change *inside* it goes through that app's tools. If they cannot make the change, mAgent says what is missing instead of writing workspace files as a stand-in.

### Figma

Figma's desktop MCP server (`http://127.0.0.1:3845/mcp`) only **reads** designs. Figma allows canvas writes (`use_figma`) only through its remote server, and only for clients on Figma's approved list, which mAgent is not on. To create pages, components or tokens in Figma, use mAgent's own `figma_*` tools: set `MAGENT_FIGMA_ROOT` to an opencode-figma clone (see `integrations/figma/README.md`), or ask mAgent to build a small Figma bridge of your own. You can keep both: the MCP server for reading, `figma_*` for writing.

## Code

`magent/core/mcp_config.py` (files, approval, edits) · `magent/core/mcp_client.py` (transports) · `magent/core/mcp_oauth.py` (sign-in) · `magent/core/mcp_hub.py` (connections, tools, status) · `magent/tools/mcp_setup.py` (agent setup + test tools) · `magent/interface/mcp_commands.py` (`/mcp`) · Desktop: `bridge/magent_desktop_bridge/mcp_api.py`, `src/components/McpPanel.tsx`
