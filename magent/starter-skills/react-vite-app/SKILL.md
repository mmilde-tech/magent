---
name: react-vite-app
description: Run, change and check React or Vite apps (components, hooks, state, build).
version: 1.0.0
triggers: react, vite, component, hook, usestate, useeffect, props, jsx, tsx, render, state, page, button, build, npm
packages: react, vite, next, preact, vue, svelte
---

# react-vite-app

## Before editing
- Read `package.json` scripts. Find the component in the repo_map, then its parent (who passes the props) and where the state lives.
- Use the styling and state library that is already there. Do not add a package without asking.

## Rules that prevent the common bugs
- Never change state in place. `setItems([...items, x])`, and `setCount(c => c + 1)` when the new value needs the old one.
- `useEffect`: list every value it reads, return a cleanup for listeners, timers and subscriptions. Do not use an effect for something you can compute while rendering.
- Hooks go at the top of the component, never inside `if` or loops.
- List keys are stable ids, not the index.
- An input is either controlled (`value` + `onChange`) or not. Start with `""`, not `undefined`.
- "Too many re-renders" means a setter runs during render: `onClick={save()}` should be `onClick={save}`.

## Check it
1. `validate_syntax` on changed files, then `run_check` (type check) and `run_tests` if the project has them.
2. If shell is allowed, test the real app:
   - `run_terminal` with `npm run dev` and `background=true` returns the `url`. Add `keep_running=true` only if the user wants the app to stay open.
   - `verify_runtime` with `page` = that url. Start with `wait_for` on a visible element, because the app draws itself after loading. Then click, fill or drag, and `evaluate` to read the result.
   - Page empty or wrong? `background_process` with `read` shows compile errors.
   - The dev server reloads after each edit. Do not start it again.
3. `npm run build` ends by itself and finds bad imports.
4. `.jsx`/`.tsx` pages do not run from plain files, so `verify_runtime` on the source `index.html` proves nothing.
