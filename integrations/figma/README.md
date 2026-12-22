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

- `figma_preflight` / `figma_context` — confirm the connection and selection
- `figma_build` / `figma_recipe` — create UI components
- `figma_render` — render JSX components
- `figma_tokens` — read design tokens
- `figma_export` / `figma_screenshot` — export designs

In mAgent, `/status` shows whether the Figma tools are on; `MAGENT_FIGMA_TOOLS=0` turns them off.
Load the **figma-desktop** skill for the workflow.

## Troubleshooting

1. Figma Desktop must be running with a design file open
2. `node --version` must work
3. `npm install` must have run in the opencode-figma folder
4. `MAGENT_FIGMA_ROOT` must point to that folder (open a new terminal after `setx`)

The first Figma tool call connects automatically once a design file is open.
