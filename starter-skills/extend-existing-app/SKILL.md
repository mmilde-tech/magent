---
name: extend-existing-app
description: Add features to an existing codebase without breaking working behavior.
version: 1.0.0
---

# extend-existing-app

Greenfield rules do not apply. The app already runs.

## Workflow

1. `read_file` (with line_numbers on large files) on every file you will change **before** any patch.
2. `load_skill` verify-work — you must prove behavior, not only syntax.
3. **One slice at a time:** e.g. data model in JS first, then UI, then CSS — validate_syntax after each file.
4. Prefer `apply_patch` / small `edit_file` hunks. Avoid `write_file` whole-file replacements unless the file is tiny or new.
   mAgent may **block** further edits on one path in a turn after ~120 lines changed (see `MAGENT_MAX_EDIT_LINES_PER_FILE_PER_TURN`) — split work across steps or user messages.
5. **Preserve wiring:** keep `init()`, event listeners, and `render*` flows intact; extend with delegation or new functions instead of deleting blocks you have not read.
6. If the user reports breakage: `list_file_backups` → `restore_file` per path (or user runs `/undo`), then fix surgically.

## Static HTML/JS apps

- Touching `scripts.js` without reading it in the same turn is a common failure mode.
- CSS: scope new rules; do not restyle all `input[type=range]` or `.control-group` globally.
- Claim “done” only after validate_syntax on touched paths and naming what the user should click/test once.

## Revert requests

Use `restore_file` (mAgent backups), not a guessed full file rewrite. Tell the user `/undo` reverts the whole last agent turn.