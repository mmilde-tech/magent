# mAgent — trust & verification roadmap

This document describes how mAgent checks edits today and planned improvements (Phases C–E).  
**Primary stack assumed:** HTML, CSS, JS, Python, React + TypeScript.

**Static HTML on a small GPU:** see [RELIABLE_STATIC_WEB.md](RELIABLE_STATIC_WEB.md) (llama + Qwen, `magent/config.py` profile, prompts).

## Implemented: Phase A — completion gate

When the model stops calling tools and tries to end a turn:

1. Every path touched via `write_file` / `edit_file` in that turn is collected.
2. `validate_syntax` runs on each path (same logic as the tool).
3. If any file has **`valid: false`**, the turn **does not finish**. The agent gets an automatic user-style nudge to fix errors (up to `SYNTAX_GATE_MAX_RETRIES` in `magent/config.py`, default 4).
4. The **chat log** shows dim progress lines for per-edit `syntax_check` and a **Syntax gate** summary (`FAIL` / `UNKNOWN` / `Gate: passed`).

Settings in `magent/config.py`:

| Setting | Default | Meaning |
|---------|---------|---------|
| `SYNTAX_GATE_ENABLED` | `True` | Turn cannot complete while edited files fail syntax checks. |
| `SYNTAX_GATE_MAX_RETRIES` | `4` | Auto re-prompts to fix before giving up. |
| `SYNTAX_GATE_STRICT_UNKNOWN` | `False` | If `True`, files with `valid: null` (e.g. missing Node) also block completion. |

After a failed gate with exhausted retries, the UI reports an **error**; files may still be broken—inspect them in your editor.

### Delivery & work-claim intents (`magent/core/intent_signals.py`)

Trust gates infer user intent from **structure first**, then text:

- **Paths** — `index.html`, `css/foo.css` in the message (any language).
- **Markup** — HTML tags, `class=` / `id=`, CSS selectors like `.card` (not confused with `file.ext`).
- **Read vs edit** — explain/review verbs (EN + DE/FR/ES/BG) and pure `?` questions without edit cues.
- **Page delivery** — i18n “page” words + edit cues trigger `index.html` delivery rules where profiles allow it.

English-only regex in `magent/core/turn_integrity.py` remains as a fallback for edge cases.

---

## Implemented: Phase B — validators + universal lint

**Code:** `magent/tools/verification.py` (registry), `magent/tools/validator_capabilities.py` (Node/tsc/esbuild probe).

### Universal pre-lint (all checked extensions)

Runs before language-specific rules:

- NUL bytes
- Markdown-style `===` / `---` separator lines
- Heuristic `{}` `()` `[]` balance (language-aware comment stripping)

### Extension registry

| Extensions | Method |
|------------|--------|
| `.py` | `py_compile` |
| `.json` | `json.loads` |
| `.js`, `.mjs`, `.cjs` | `node --check` |
| `.jsx` | `esbuild` (bundle to temp file) |
| `.ts`, `.tsx` | `tsc --noEmit` via nearest `tsconfig.json`, else single-file `tsc`, else `esbuild` |
| `.css`, `.scss` | CSS heuristics (after universal) |
| `.html`, `.htm` | HTML heuristics + parser |
| `.toml` | `tomllib` (stdlib) |
| `.yaml`, `.yml` | PyYAML if installed, else `valid: null` with note |
| `.md`, `.txt` | Universal lint only |
| other | Not auto-checked unless added to `SYNTAX_CHECK_EXTENSIONS` |

### Toolchain probe

- Cached probe for `node`, `tsc`, `esbuild`, and `npx` fallbacks.
- **`/status`** prints **Syntax toolchain** lines.
- When validation needs Node/tsc and they are missing, `validate_syntax` returns **`valid: null`** plus `toolchain` hints (not silent success).

### Web coherence bundle (`[WEB]` in syntax gate)

When touched paths include static **HTML/CSS/JS**, the gate runs **`magent/tools/web_coherence.py`** (linked assets, theme CSS, JS/HTML id wiring, duplicate closing tags, etc.).

- **Duplicate `<script src>`** — flags only when the **same** script URL appears twice on a page. Different files (e.g. CDN Chart.js + local `js/app.js`) are allowed.
- Linked missing `.css`/`.js` from HTML may surface as warnings on write and as gate failures when relevant paths are edited.

See also [RELIABLE_STATIC_WEB.md](RELIABLE_STATIC_WEB.md) for static-site smoke and prompts.

**React/TS note:** If the workspace has `tsconfig.json`, edits to `.ts`/`.tsx` run **project** `tsc --noEmit` (whole project must typecheck). For small standalone files without tsconfig, single-file `tsc` or `esbuild` is used.

`verify_file` only checks existence/size—not syntax.

### Work-claim & target-file gates

Local models often **paste diffs in chat** or say “fixed” without calling `edit_file`. mAgent now blocks that:

| Gate | When |
|------|------|
| **Work-claim** | User asked to fix/edit + agent claims fixed/pastes a patch, but **no successful** `write_file`/`edit_file` this turn |
| **Target-file** | Paths from the user/agent message still **`valid: false`** on disk (even if never “touched”) |

Settings: `WORK_CLAIM_GATE_ENABLED`, `TARGET_FILE_GATE_ENABLED`, `MAX_WORK_CLAIM_RETRIES` in `magent/config.py`.

`edit_file` failures now include a **context_excerpt** (line numbers) when `old_string` does not match.

### Edit diffs in chat

After each successful `write_file` / `edit_file`:

- Chat log: header `path +N -M` and unified diff (green `+`, red `-`).
- Chat log: short `Diff path (+N -M)` progress line.
- `/diff path` uses the same colored renderer (from session backups).

| Setting | Default | Meaning |
|---------|---------|---------|
| `SHOW_EDIT_DIFF_ON_SAVE` | `True` | Auto-show diff after tool save |
| `MAX_EDIT_DIFF_LINES` | `100` | Truncate; full diff via `/diff` |

---

## Implemented: Phase C — `verify.yaml` project hooks

**Goal:** “Green” means your repo’s commands pass, not only file parsers.

1. Add **`.local-agent/verify.yaml`** in the workspace (copy from `docs/examples/verify.yaml.example`).
2. After the **syntax + web coherence** gate passes, matching hooks run via PowerShell in the workspace.
3. Requires **FULL** permission (`/permissions`) unless `VERIFY_GATE_SKIP_WITHOUT_FULL = True` in `magent/config.py`.
4. Failed hooks block turn completion (nudge + up to `VERIFY_GATE_MAX_RETRIES`).

| Setting | Default | Meaning |
|---------|---------|---------|
| `VERIFY_GATE_ENABLED` | `True` | Run verify hooks when `verify.yaml` exists |
| `VERIFY_GATE_MAX_RETRIES` | `2` | Auto re-prompts after hook failure |
| `VERIFY_GATE_SKIP_WITHOUT_FULL` | `True` | If `False`, missing FULL blocks when verify.yaml exists |
| `PROMPT_FOR_FULL_SHELL` | `True` | Allow/Deny dialog for verify.yaml (and blocked `run_terminal`) before skipping |

**Commands:** `/doctor` (model server + vision + verify.yaml sanity), `/verify` (list hooks), `/verify run` (dry-run all hooks; use `/verify run index.html` to test matches).

**Typical React/TS:** `npx tsc --noEmit`, `npm run lint`, `npm test` as `after_edit` entries with `match` globs.

**Browser smoke (built-in):** Playwright runs from the **mAgent venv** — no npm in user projects. See **`docs/PLAYWRIGHT_VERIFY.md`**. Optional `verify.yaml` is only for extra commands (lint, custom tests).

---

## Implemented: Runtime behavioral verification

**Goal:** Catch bugs where **syntax and smoke pass** but **computed style or interaction** is wrong (e.g. invalid `backgroundImage` value, preview not updating).

| Mechanism | Description |
|-----------|-------------|
| **`verify_runtime` tool** | On-demand Playwright steps in the mAgent venv (`assert_computed_style`, `click`, `assert_evaluate`, …) |
| **`runtime-verify.yaml` gate** | Optional `.local-agent/runtime-verify.yaml` in the **workspace** — suites run at turn end when matched files were edited |

| Setting | Default | Meaning |
|---------|---------|---------|
| `RUNTIME_VERIFY_GATE_ENABLED` | on | Run YAML suites when the file exists |
| `RUNTIME_VERIFY_GATE_MAX_RETRIES` | `1` | Nudge loop when behavioral checks fail |
| `RUNTIME_VERIFY_SKIP_UNAVAILABLE` | on | Skip gate if Playwright missing (do not block) |

### Browser proof for bug reports

When the user reports wrong behavior of a static page and HTML/JS was edited, the turn needs a `verify_runtime` check with an assertion. mAgent then runs the same steps on the files from before the request (`magent/core/browser_proof.py`). The check must **fail there and pass now**; one that passes on both does not show the bug. After the retries the turn still ends, but the reply says **Not proven in the browser** and open issues are not closed as done. A `runtime-verify.yaml` suite that only checks for JS errors is reported as `page loads`, not `passed`.

| Setting | Default | Meaning |
|---------|---------|---------|
| `MAGENT_BROWSER_PROOF_GATE` | on | Ask for the proof |
| `MAGENT_BROWSER_PROOF_GATE_MAX_RETRIES` | `2` | How often the model is sent back |
| `MAGENT_BROWSER_PROOF_STEP_BONUS` | `8` | Tool steps it gets for that late in a turn |

**Page check.** For such a report mAgent opens the page itself before the first edit and gives the model what it measured: JavaScript and console errors and, when the message is about something that is not rendered or animated, the state of the canvas (`magent/tools/canvas_probe.py`): never started, nothing drawn, or a shader that reads a texture without content. The same check runs again at the end of the turn. While it fails the fix is **not proven**, even if the model's own check passes. Each newly found cause gives one more retry (at most 2 extra). The steps are also open to the model: `{"assert_canvas_drawn": "#id"}` and `{"assert_canvas_animates": "#id"}`.

Example file: `docs/examples/runtime-verify.yaml.example`. Full reference: **`docs/RUNTIME_VERIFY.md`**.

**Contrast vs behavior:** Web smoke contrast checks a fixed selector list (`h1`, buttons, …) and may show **NOTE — not measured** on photos/gradients — not a FAIL. Use **runtime verify** when the user cares about a specific preview element or control.

---

## Phase D — operational habits (no code required)

| Habit | Why |
|--------|-----|
| `/clear` after milestones | Less drift; model re-reads system rules; faster after large `read_file`. Does **not** restart llama-server — use **`/server`** if `/doctor` shows offline. |
| EDIT vs FULL | Default EDIT; use FULL when npm/tsc/eslint must run. |
| PLAN then ACT | Multi-file React work stays structured. |
| Install Node + `typescript` in project | Required for `.js` and React `.ts`/`.tsx` checks. |
| Scoped fix prompts | e.g. “fix lines 146–152” — avoids 10+ min LM waits on huge files (client timeout ~600s). |
| Ctrl+C | Cancel a stuck step; llama-server/LM Studio may still finish unless the client disconnects. |

---

## Model trust (local GGUF)

When `MAGENT_LLAMA_MODEL` is set, mAgent reads **GGUF metadata only** (no tensor load) and heuristically scans the embedded **Jinja chat template** for patterns associated with historic template-injection issues. Optional **SHA256** is compared to `magent/security/model_fingerprints.json` (official builds users often run).

| Command / hook | Behavior |
|----------------|----------|
| Startup | Warn once if findings (template risk, missing file, LAN bind, unknown provenance) |
| `/doctor` | Model trust section (metadata; hash if `MAGENT_MODEL_TRUST_HASH=1`) |
| `/model audit` | Full report; default includes SHA256 (`MAGENT_MODEL_TRUST_HASH_AUDIT=1`) |
| `/model audit quick` | Metadata + template only (fast) |

Env: `MAGENT_MODEL_TRUST=0` off · `MAGENT_MODEL_TRUST_STRICT=1` elevates critical findings · add fingerprints for your quant when you standardize on a file.

This does **not** detect weight-only backdoors (agent/tool blast radius is still the main risk — keep secrets out of the workspace and shell on confirm).

### CSS form controls (web coherence gate)

When static HTML/CSS/JS is edited, the web coherence bundle runs `magent/tools/css_form_controls.py` heuristics on touched CSS. It warns on **padding/border/width:100%** on broad `input[type=range]` rules (common slider regressions). Warnings appear in the syntax gate like other WEB coherence issues.

User messages that mention **broken sliders / opacity / range** also get `[mAgent form controls]` scope text. Optional Playwright hook: [examples/verify-static-controls.yaml.example](examples/verify-static-controls.yaml.example).

### Shell exfil guard (FULL permission)

When the model calls `run_terminal`, mAgent may **block** obvious “upload `.env` / keys via curl” commands or show an **EXFIL RISK** Allow dialog when network tools and secrets appear together. Those commands never join the session allowlist. See [SHELL_SAFETY.md](SHELL_SAFETY.md) (`MAGENT_SHELL_EXFIL_GUARD`, default on).

---

## Phase E — product hardening (planned)

- **`/doctor`**: llama-server or LM Studio, Node/tsc on PATH, workspace writable, optional `verify.yaml` valid.
- **Regression fixtures** for mAgent’s own `validate_syntax` / gate behavior.
- **Optional diff review** before large writes in EDIT mode.
- **UI badges** on the sidebar: last gate pass/fail/unknown per session.

---

## Suggested order when you return to this

1. Phase **C** — `verify.yaml` for `npm run lint` / custom scripts.
2. **Runtime verify** — `runtime-verify.yaml` for static pages with interactive previews.
3. Phase **E** — `/doctor` + automated tests for the gate.

Phase A enforces completion; Phase B adds parsers and toolchain checks; Phase C adds **whole-project** truth beyond single files; runtime verify adds **browser behavior** beyond syntax and generic smoke.
