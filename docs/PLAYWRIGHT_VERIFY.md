# Browser smoke (mAgent-owned)

## Design

mAgent is **standalone**: browser checks use **Playwright installed in the mAgent virtualenv**, not in the user’s project folder.

| Layer | Location | Purpose |
|-------|----------|---------|
| **Built-in web smoke** | `magent/tools/builtin_web_smoke.py` | After HTML/CSS/JS edits, serves `index.html` from the workspace and checks load errors, optional `#theme-toggle` behavior |
| **Optional hooks** | Workspace `.local-agent/verify.yaml` | Extra commands only when you need them (`npm test`, `pytest`, etc.) |

## One-time setup (mAgent folder only)

```powershell
cd C:\tools\magent
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m playwright install chromium
```

`run.bat` creates the venv and installs Python deps; run the `playwright install` line once (or use `/doctor` — it reports if Chromium is missing).

## Config (`magent/config.py`)

| Setting | Default | Meaning |
|---------|---------|---------|
| `BUILTIN_WEB_SMOKE_ENABLED` | `True` | Run smoke when web files were edited and `index.html` exists |
| `BUILTIN_WEB_SMOKE_SKIP_UNAVAILABLE` | `True` | Skip (don’t block) if Playwright/Chromium not installed yet |

## When it runs

After syntax + web coherence gates, if any touched file is `.html` / `.css` / `.js` and the workspace has `index.html`:

1. **HTML source lint** on **every touched `.html`** plus `index.html` when present — malformed closes like `</div class="…">`, tag mismatch, unclosed tags (`tools.verification.lint_html`).
2. mAgent starts a tiny static server on a free localhost port.
3. Chromium (headless) loads **each** of those HTML pages (load/JS/DOM layout/contrast per page).
3b. **Theme toggle + vision PNGs** run on the **primary** page only (`index.html` if it exists, otherwise the touched HTML).
3a. **DOM layout** (`BUILTIN_WEB_SMOKE_DOM_LAYOUT`): detects flex/grid containers whose child blocks also appear as following siblings (early `</div>` / broken wrapper).
4. Fails on HTTP error, JS `pageerror`, broken theme toggle (if `#theme-toggle` exists).
5. **Contrast audit** (`BUILTIN_WEB_SMOKE_CONTRAST`): `body`, `h1`, `#theme-toggle`, `.card`, `.card-text`, buttons — WCAG-style ratio in **light** and **dark** (after toggle). Gradient/image backgrounds use the **darkest parsed stop** as a conservative estimate; if contrast cannot be measured reliably (e.g. photo backgrounds), smoke shows **NOTE contrast (…) — not measured** in the gate summary and `contrast_not_measured` in `run_web_smoke` output — **not a failure**.
6. Saves PNG screenshots under **`.local-agent/smoke-captures/`** (`smoke-light.png`, `smoke-dark.png` after toggle).
7. **Vision review** (optional): when `BUILTIN_WEB_SMOKE_VISION_ON_WEB_EDIT` is on and a VLM is configured (`MAGENT_VISION_LLAMA_MODEL` / dual llama on **:8081**, or `MAGENT_VISION_LM_HOST` + LM Studio). `BUILTIN_WEB_SMOKE_VISION_REQUIRED_ON_WEB_EDIT` defaults **off** (`MAGENT_SMOKE_VISION_REQUIRED=0`). Subjective VLM notes can be **advisory**; smoke fix nudges only list concrete failures — see `magent/core/smoke_guidance.py`.

No `package.json` or `node_modules` in the user project.

**Text-only coder (Qwen Coder on llama):** contrast + PNGs still run; vision review uses the **vision bridge** when `MAGENT_VISION_LLAMA_MODEL` is set. Turn off auto vision on edit with `/settings smoke_vision_on_edit off`.

## Optional `verify.yaml`

Use only for **extra** checks mAgent does not know about (copy from `docs/examples/verify.yaml.example`).

## Behavioral checks (preview / DOM)

Syntax and smoke do not prove that a specific element’s **computed style** changes after a click. For that, use **`verify_runtime`** or `.local-agent/runtime-verify.yaml` — see [RUNTIME_VERIFY.md](RUNTIME_VERIFY.md).
