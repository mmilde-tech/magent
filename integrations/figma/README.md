# Figma Desktop integration (optional)

mAgent can drive **Figma Desktop** through the `figma_*` tools, using the
[opencode-figma](https://github.com/mmilde-tech/opencode-figma) bridge (local CDP — nothing is sent to the cloud).
This is optional; mAgent works without it.

## Prerequisites

1. A clone of **opencode-figma** (any folder, e.g. `C:\tools\opencode-figma`)
2. **Node.js 18+** on `PATH`
3. **Figma Desktop** running with a design file open (not just the home screen)

## Setup

1. Point mAgent at your clone (run from this folder):

   ```bat
   configure_figma.bat "C:\tools\opencode-figma"
   ```

   or set it yourself: `setx MAGENT_FIGMA_ROOT "C:\tools\opencode-figma"`, then open a new terminal.

2. Install its dependencies:

   ```bat
   cd C:\tools\opencode-figma
   npm install
   ```

3. Check the setup:

   ```bat
   python integrations\figma\verify_figma_setup.py
   ```

   (`setup_figma_env.py` runs a shorter check of the same settings.)

## Tools

mAgent reads the plugin's own tool list, hints and skills, so every plugin tool is available — also new
ones after you update the plugin (the list is cached and re-read when the plugin's source changes).

- **Every turn** (while the plugin is on): `figma_preflight`, `figma_context`, `figma_tool_info`, `figma_call`.
- **A request about Figma** (or a follow-up within 30 minutes of using a Figma tool): the core tools
  (`figma_render`, `figma_set`, `figma_find`, `figma_screenshot`, `figma_lint`, `figma_recipe`, `figma_build`, …)
  plus the groups that fit the request — design system (`figma_ds_setup`, `figma_tokens`, variables), logo, icons,
  campaign / poster, illustration, glass / gradient / material, images, review / accessibility, typography, mobile.
  Also the plugin's design hints for that request and its best-fitting skill (`load_skill` loads the others).
- `figma_call name=<tool> args={…}` runs any plugin tool; `figma_tool_info` lists them all, or shows one tool's
  full guide and arguments.

Limits for small local models: `MAGENT_FIGMA_MAX_TOOLS` (default 20) and `MAGENT_FIGMA_HINTS_MAX_CHARS`
(default 4000). `/status` shows how many plugin tools mAgent found; `MAGENT_FIGMA_TOOLS=0` turns them off.

## Without opencode-figma

- **Figma's desktop MCP server** (`http://127.0.0.1:3845/mcp`): ask mAgent to "set up an MCP connection to Figma".
  It reads designs (structure, code, screenshots, variables) but cannot change them.
- **Your own bridge**: ask e.g. "create a simple CLI bridge between mAgent and Figma". mAgent writes a small
  development plugin, a local WebSocket relay and a CLI in your workspace (skill `figma-bridge-build`) — no
  opencode-figma, no MCP. You import the plugin once in Figma (Plugins → Development → Import plugin from
  manifest…). Afterwards "use my bridge to …" works through that CLI.

## Troubleshooting

1. Figma Desktop must be running with a design file open
2. `node --version` must work
3. `npm install` must have run in the opencode-figma folder
4. `MAGENT_FIGMA_ROOT` must point to that folder (open a new terminal after `setx`)

The first Figma tool call connects automatically once a design file is open.
