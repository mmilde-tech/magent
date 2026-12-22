---
name: figma-desktop
description: Control Figma Desktop via opencode-figma (CDP) from mAgent figma_* tools.
triggers: figma
---

# Figma via mAgent (opencode-figma)

## Prerequisites

1. `MAGENT_FIGMA_ROOT` points at your opencode-figma clone (e.g. `C:\tools\opencode-figma`).
2. `npm install` has been run in that folder.
3. Figma Desktop is running with a **design file** open (not only the home screen).
4. `/status` shows **Figma tools: on**.

## Workflow

1. `figma_preflight` or `figma_context` — confirm CDP and selection.
2. Reusable UI → `figma_build` / `figma_recipe` (button, input, card, …).
3. Layouts using components → `figma_render` with `<Instance component="Button" …/>`.
4. Tokens → `figma_tokens` preset `shadcn` or `tailwind`.
5. QA → `figma_lint`, `figma_analyze`.
6. Handoff to code → `figma_export` / `figma_screenshot`.

## Rules

- Never answer with manual Figma UI click tutorials — always call `figma_*` tools.
- `figma_connect` is optional; mutating tools auto-connect when possible.
- Prefer `var:name` for design tokens in `figma_set` and JSX props.