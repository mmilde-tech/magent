# MCP (Model Context Protocol) in mAgent

Optional **stdio MCP servers** add third-party tools to mAgent — default **off**. Servers start only when you call **`mcp_status`** or an `mcp__*` tool (not when the workspace opens).

## Enable

```powershell
set MAGENT_MCP=1
```

Or in the workspace profile (when `MAGENT_MCP` is not set):

```yaml
# .local-agent/magent.profile.yaml
mcp:
  enabled: true
  confirm: true
```

## Configure servers

Create **`.local-agent/mcp.json`** in your project (standard `mcpServers` JSON):

```json
{
  "mcpServers": {
    "demo": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-memory"],
      "env": {},
      "autoApprove": []
    }
  }
}
```

| Field | Meaning |
|-------|---------|
| `command` / `args` | Stdio server launch (common MCP editor layout) |
| `env` | Extra environment variables |
| `cwd` | Working directory (defaults to workspace) |
| `disabled` | Skip this server |
| `autoApprove` | Tool names that skip the confirm dialog |
| `timeoutSec` | Per-call timeout (10–300) |

## Tool names

Remote tools appear as:

```text
mcp__<server>__<tool>
```

Example: `mcp__demo__echo`

Built-in **`mcp_status`** lists servers, errors, and registered tool names (ACT mode only).

## Safety

| Flag | Default | Effect |
|------|---------|--------|
| `MAGENT_MCP_CONFIRM` | `1` | Prompt before each `mcp__*` call unless auto-approved |
| `MAGENT_MCP_AUTO_APPROVE_ALL` | `0` | Skip all MCP confirms (not recommended) |

Per-server `autoApprove` whitelists specific tool names.

MCP tools are **not** exposed in ASK/read-only turns — use **ACT**.

## Limits

- Max **32** MCP tools in the model schema (context protection).
- MCP results truncated at ~24k chars.
- No HTTP/SSE transport in this release — **stdio only**.

## Profile file

See `examples/magent.profile.yaml.example` for repo map, gates, git snapshot, and MCP in one file.