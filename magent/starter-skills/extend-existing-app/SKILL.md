---
name: extend-existing-app
description: Add features to an existing codebase without breaking working behavior.
triggers: add a feature, add feature, new feature, extend the
needs: code
version: 1.0.0
---

# extend-existing-app

Greenfield rules do not apply. The app already runs.

## Workflow

1. `read_file` with `symbol` on every function you will change **before** any edit, and find its callers.
2. Prove behavior, not only syntax: run the feature once (`verify_runtime` with click, drag or press; `run_tests`).
3. **One slice at a time:** e.g. data model in JS first, then UI, then CSS — validate_syntax after each file.
4. Prefer small `edit_file` hunks. Avoid `write_file` whole-file replacements unless the file is tiny or new.
   mAgent may **block** further edits on one path in a turn after ~120 lines changed (see `MAGENT_MAX_EDIT_LINES_PER_FILE_PER_TURN`) — split work across steps or user messages.
5. **Preserve wiring:** keep `init()`, event listeners, and `render*` flows intact; extend with delegation or new functions instead of deleting blocks you have not read.
6. If the user reports breakage: fix the cause with a small edit. The user can run `/undo` to take back the whole turn.

## Static HTML/JS apps

- Touching `scripts.js` without reading it in the same turn is a common failure mode.
- CSS: scope new rules; do not restyle all `input[type=range]` or `.control-group` globally.
- Claim “done” only after validate_syntax on touched paths and naming what the user should click/test once.

## Revert requests

Use `restore_file` (offered when the user asks to revert), not a guessed full file rewrite. Tell the user `/undo` reverts the whole last agent turn.