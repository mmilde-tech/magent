# Reliable static HTML/CSS/JS with mAgent (small GPU)

Practical setup for **vanilla static sites** (`index.html`, `css/`, `js/`) with **Qwen Coder on llama-server** (or LM Studio) on a **~4 GB VRAM** GPU. mAgent verifies **paths and bytes on disk**, not a catalog of CSS classes or HTML widgets.

Related: [TRUST_AND_VERIFICATION.md](TRUST_AND_VERIFICATION.md), [PLAYWRIGHT_VERIFY.md](PLAYWRIGHT_VERIFY.md), [RUNTIME_VERIFY.md](RUNTIME_VERIFY.md).

---

## What “reliable” means in mAgent

After a successful turn you should see:

1. **Completion** panel — files actually updated + gate status (syntax, delivery, read-before-edit, smoke, verify).
2. **Note (mAgent):** if the model’s summary mentions wrong paths (e.g. `backups/…` or files that were not edited).
3. Live page matches the task — check in the browser; gates catch many breaks but are not a full design QA suite.

---

## Models (4 GB VRAM) — llama-server recommended

| Setting | Suggested |
|---------|-----------|
| **Model (coding)** | `qwen/qwen3.5-9b` (Q4_K_M or similar) |
| **Context** | 8192–12288 (not max catalog slider) |
| **GPU layers** | As high as stable; concurrency **1** |
| **Vision model** | Optional — only if you enable vision-required smoke (see below) |

**Avoid** on 4 GB: Gemma/Qwen 26B+, 35B MoE, large Llama stacks — slow, OOM, or weak tool calling.

### Vision — `/attach` + smoke (4 GB)

| Goal | Setup |
|------|--------|
| **Coder only, no attach** | Llama or LM Studio text model only; no `MAGENT_VISION_LLAMA_MODEL` |
| **Screenshots + Qwen Coder (llama)** | `MAGENT_VISION_LLAMA_MODEL` + `mmproj` — second llama on **:8081** — [LLAMA_SERVER.md](LLAMA_SERVER.md) |
| **Screenshots + LM Studio coder** | VLM in LM Studio on `:1234`; `MAGENT_VISION_LM_HOST` + `MAGENT_VISION_MODEL_ID` |
| **Smoke VLM after HTML edits** | `/settings smoke_vision_on_edit on` — off by default on small GPUs |

Text coders still get **HTML lint**, **DOM layout orphan** checks, and optional **contrast** smoke without a VLM. Contrast failures name a **selector** — the agent should not rewrite `body` unless the failure says so.

**Images:** F2, `/attach`, or `"C:\path\shot.png" describe the image` in the task (quoted paths with spaces). “Describe / read image” = **Image Q&A** (no project scan). “Fix …” + screenshot = vision summary + edits. Intent uses your words only, not the VLM summary text. **`/status`** shows vision bridge when configured.

---

## Config profile: static site on 4 GB (recommended)

Edit `magent/config.py` in the mAgent repo (restart mAgent after changes):

```python
# Trust gates — keep on
SYNTAX_GATE_ENABLED = True
DELIVERY_GATE_ENABLED = True
READ_BEFORE_EDIT_ENABLED = True
READ_BEFORE_EDIT_GATE_ON_COMPLETE = True
WORK_CLAIM_GATE_ENABLED = True

# Browser smoke (mAgent venv Playwright — not in your project)
BUILTIN_WEB_SMOKE_ENABLED = True
BUILTIN_WEB_SMOKE_DOM_LAYOUT = True
BUILTIN_WEB_SMOKE_CONTRAST = True

# Small GPU: do not block on missing VLM
BUILTIN_WEB_SMOKE_VISION_REQUIRED_ON_WEB_EDIT = False
BUILTIN_WEB_SMOKE_VISION_SKIP_NON_VLM = True

# Optional: skip smoke if Chromium not installed (dev only)
# BUILTIN_WEB_SMOKE_SKIP_UNAVAILABLE = True
```

One-time Playwright (mAgent folder only):

```powershell
cd C:\tools\magent
.\.venv\Scripts\python -m playwright install chromium
```

---

## How gates help static HTML work

| Gate | What it checks |
|------|----------------|
| **Read-before-edit** | `read_file` on a path before `edit_file`/`write_file` (existing files) |
| **Theme CSS lint** | Duplicate `body.dark-mode` blocks, light `--color-bg` tokens (`magent/tools/web_coherence.py`) |
| **Syntax** | HTML/CSS/JS structure heuristics + validators |
| **Delivery** | User-named files touched; `index.html` for markup tasks; file **hash** changed (no no-op “success”) |
| **Web smoke** | HTML source lint, flex/grid orphan DOM, load/JS, theme toggle, contrast (gradient-safe; **NOTE** when not measurable) |
| **Runtime verify** | Optional YAML gate — clicks + computed style on elements you name (`#preview`, …) |
| **Work-claim** | No “I fixed it” in chat without tool writes |

No need to list every component name in config — name **files** in the prompt when you can.

---

## Prompt patterns that work

### HTML structure (add/remove blocks)

```
In index.html only: remove the last two div.card blocks.
Do not rewrite the whole file. read_file first, then edit_file with exact old_string.
```

### Named CSS

```
In css/styles.css: darken .primary-btn background for WCAG contrast.
read_file css/styles.css before editing.
```

### Scoped change

```
Only touch index.html and css/styles.css — add a footer section to the page markup in index.html.
```

### Preview or control “does not work” (syntax OK)

Describe the bug in plain language, e.g. “sliders don’t update the preview.” On repair turns, mAgent
auto-builds `.local-agent/runtime-verify.yaml` and blocks “done” until Playwright checks pass.
You do **not** need to copy examples or call `/smoke`.

### After a failed turn

- `/diff index.html` — what changed on disk  
- `/rollback index.html` — restore from mAgent backup if needed  
- `/smoke` — run browser checks on demand  
- `/clear` — shorten context if the model loops  

---

## Workspace layout

```
your-project/
  index.html
  css/styles.css
  js/scripts.js
  .local-agent/
    verify.yaml          # optional shell hooks (npm test, …)
    runtime-verify.yaml  # optional behavioral Playwright suites (preview/DOM)
    smoke-captures/      # smoke PNGs (git-ignore if you want)
```

Optional `verify.yaml` — **your** shell commands (e.g. `npm test`). Built-in smoke is the main **generic** web gate. For **preview panels and controls**, add `runtime-verify.yaml` or ask the agent to call **`verify_runtime`** — see [RUNTIME_VERIFY.md](RUNTIME_VERIFY.md).

**Never edit** paths like `backups/<hash>/…` — those are mAgent snapshots, not your live files.

---

## Session workflow

1. `magent -w "C:\path\to\your-static-site"`
2. `/doctor` — llama-server (or LM Studio), tool smoke, vision bridge, Chromium
3. Pick a coder alias with `/model` or set `MAGENT_LLAMA_MODEL` to the right GGUF
4. Small tasks; **`/clear`** between big unrelated tasks
5. Read **Completion** + **Note (mAgent)** at the end of each turn
6. Open `index.html` in the browser to confirm layout

---

## Troubleshooting

| Symptom | What to do |
|---------|------------|
| Model claims cards/HTML changed, browser unchanged | Check **Completion → Files updated**; read **Note (mAgent)**; `/diff index.html` |
| `read_file required before edit_file` | Normal — let the agent `read_file` then retry `edit_file` |
| Delivery gate: bytes unchanged | `old_string` didn’t match — `read_file` and copy exact lines |
| Smoke passes, layout still wrong | Smoke doesn’t judge design; DOM/HTML gates catch structure, not every visual bug |
| Turn blocked on vision | Use a VLM or set `BUILTIN_WEB_SMOKE_VISION_REQUIRED_ON_WEB_EDIT = False` |
| `old_string not found` | Wrong snippet; smaller unique block from `read_file`; avoid full-file `edit_file` |

---

## Slash commands (while busy)

Passive (overlay, **Esc** to return): `/help`, `/status`, `/diff path`, … — see `/help`.

Mutating: `/clear`, `/model`, edits — may queue or prompt if a turn is running.

---

## Summary

On a **4 GB** card: **Qwen 3.5 9B** for edits, **vision-required off**, **trust gates on**, **name files in prompts**, trust the **Completion** panel over the model’s prose. For layout-heavy sessions, add a **small VLM** or review `.local-agent/smoke-captures/` yourself.