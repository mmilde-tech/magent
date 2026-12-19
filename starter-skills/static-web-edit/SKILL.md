---
name: static-web-edit
description: Minimal, gate-friendly edits for static HTML/CSS/JS sites (read → patch → validate).
triggers: slider, range input, toggle switch, form control
version: 1.0.0
---

# static-web-edit

For static sites with `index.html` at the project root.

## Workflow

1. `list_directory` or `project_tree` — confirm entry HTML and asset paths.
2. `read_file` (with line numbers on large files) on files you will change **before** `edit_file`.
3. Use `edit_file` with 3–8 exact lines copied from `read_file` for surgical changes.
4. After each edit, use `syntax_check` in the tool result; call `validate_syntax` if unsure.
5. If the user named specific `.html` paths, edit those paths — not only `styles.css`.

## CSS form controls (sliders, toggles)

- **Range inputs:** `padding` and thick `border` on `input[type=range]` break thumb dragging in Chrome/Edge/Firefox. Use `padding: 0` and style `::-webkit-slider-runnable-track` / `::-moz-range-track`.
- **Selector blast radius:** Avoid `.control-group input[type="range"]` or `.form input[type="range"]` — it styles **every** nested slider. Use `#angle`, or `.row > input[type="range"]`, or class-specific rules (`.stop-slider`, `.opacity-slider`).
- **JS:** Prefer **event delegation** on a stable parent (`#colorStopsContainer.addEventListener('input', …)`) instead of attaching listeners inside a `render*` loop that clears innerHTML.
- **Verify:** Syntax gates pass on valid but broken UX — after slider/CSS edits, tell the user to drag each control once.

## Scope

- Do the user's stated task first; do not refactor theme/contrast unless they asked.
- Local `href`/`src` assets must exist on disk before you finish — create with `write_file` in the same turn.
- One `</body>` and coherent script/CSS links; mAgent's web coherence gate checks tag balance and duplicate bundles.

## Done

When syntax is valid and the user's ask is on disk, summarize paths changed and how to open/check the page. Load **verify-work** before claiming "done" on behavioral changes.