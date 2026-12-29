---
name: figma-desktop
description: Control Figma Desktop via opencode-figma (CDP) from mAgent figma_* tools.
triggers: figma
needs: figma-tools
---

# Figma via mAgent (opencode-figma)

## Prerequisites

1. `MAGENT_FIGMA_ROOT` points at your opencode-figma clone (e.g. `C:\tools\opencode-figma`).
2. `npm install` has been run in that folder.
3. Figma Desktop is running with a **design file** open (not only the home screen).
4. `/status` shows **Figma tools: on**.

## Workflow

1. `figma_preflight` or `figma_context` — confirm the connection and selection.
2. Your tool list holds the plugin tools that fit the request. Any other plugin tool: `figma_call`
   with `name` and `args`. `figma_tool_info` lists them all, or shows one tool's full guide.
3. Design systems → `figma_ds_setup` (presets shadcn, material, carbon, apple) or `figma_tokens`.
4. Reusable UI → `figma_recipe` / `figma_build`; layouts → `figma_render` with `<Instance component="Button" …/>`.
5. QA → `figma_screenshot`, `figma_lint`, `figma_critique`.

## Rules

- Never answer with manual Figma UI click tutorials — call the figma_* tools.
- `figma_connect` is optional; the other tools connect when Figma has a design file open.
- If a figma_* call fails with a connection error, report it — do not debug the plugin's source.
- Prefer `var:name` for design tokens in `figma_set` and JSX props.
