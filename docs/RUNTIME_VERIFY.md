# Runtime behavioral verification

Syntax checks and built-in web smoke catch many static-site bugs, but they do not prove that **computed styles** or **DOM updates** work after user interaction (for example, assigning a CSS declaration string to `element.style.backgroundImage`).

mAgent adds **runtime assertions** via:

1. **Tool** `verify_runtime` — on-demand Playwright steps in the mAgent venv (not npm in the workspace).
2. **Gate** — optional suites in `.local-agent/runtime-verify.yaml` run at turn end when matching files were edited.

## Setup

Playwright must be installed in the mAgent environment:

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

**Auto-bootstrap (default on):** On static-site turns that touch HTML/JS/CSS, mAgent scans
`index.html` and linked JS, writes `.local-agent/runtime-verify.yaml` (`magent_managed: true`),
and runs the suite at turn end. Discovery uses **interactive** checks (preview, sliders, generate
buttons) when present; otherwise a **generic** suite (landmarks, safe clicks, no JS errors).
Set `magent_managed: false` in that file to keep your own steps. Env:
`MAGENT_RUNTIME_VERIFY_AUTO_BOOTSTRAP`, `MAGENT_RUNTIME_VERIFY_AUTO_BOOTSTRAP_REPAIR`.

Manual copy still works:

```bash
mkdir -p .local-agent
cp docs/examples/runtime-verify.yaml.example .local-agent/runtime-verify.yaml
```

The agent can also call **`ensure_runtime_verify`** to regenerate the managed yaml after you change IDs.

## `verify_runtime` step types

| Step | Purpose |
|------|---------|
| `wait_for` | Wait for a CSS selector (visible) |
| `sleep_ms` | Pause |
| `click` | Click selector |
| `fill` | `{ selector, value }` |
| `assert_computed_style` | Check `getComputedStyle` (rules: `contains`, `equals`, `not_equals`, `regex`, `min_length`) |
| `assert_style_changed` | Same property must change after `after.click` or `after.evaluate` |
| `assert_evaluate` | JS must return truthy |
| `evaluate` | Run JS; the result comes back in `values` |
| `hover` | Move the mouse over a selector |
| `press` | Key on the page (`"Delete"`, `"Control+Z"`) or on an element (`{"selector": "#q", "key": "Enter"}`) |
| `drag` | `{"selector": "#handle", "dx": 40, "dy": 0}` or `{"from": [x, y], "to": "#target", "modifiers": ["Shift"]}` |
| `assert_no_js_errors` | Fail if `pageerror` was recorded |

Each step is an object keyed by its step name:

```json
[
  {"wait_for": "canvas"},
  {"sleep_ms": 1500},
  {"assert_evaluate": {"expression": "() => document.querySelectorAll('canvas').length > 0", "message": "no canvas"}},
  {"assert_no_js_errors": true}
]
```

The Playwright-style form models often write is accepted too and converted: `{"type": "wait_for", "selector": "canvas"}`, `{"type": "wait", "ms": 2500}`, `{"type": "evaluate", "expression": "..."}`, `click` / `fill` with `selector`. A step mAgent does not support (e.g. `screenshot`) fails with `step_format_error: true` and the list of valid shapes — the page was not judged, so the fix is to rewrite the steps, not to edit the page.

## YAML gate

Suites in `runtime-verify.yaml`:

- `page` — HTML path (e.g. `index.html`)
- `when_touched` — optional glob (e.g. `*.js`); omit to run on any edit when gate runs
- `steps` — same objects as the tool

Config (mAgent `magent/config.py` / env):

| Setting | Default | Meaning |
|---------|---------|---------|
| `RUNTIME_VERIFY_GATE_ENABLED` | on | Run matching YAML suites at turn end |
| `RUNTIME_VERIFY_GATE_MAX_RETRIES` | 1 | Model fix loops when behavioral checks fail |
| `RUNTIME_VERIFY_SKIP_UNAVAILABLE` | on | Skip (do not block) if Playwright is missing |

## When to use

- Preview panels, gradients, toggles, “works in editor but not in browser”
- After `validate_syntax` and `run_web_smoke` pass but the user still sees wrong UI

**Workflow:** launch `magent` from the **project folder** (not the mAgent install dir) or `magent -w path`. Run **`/doctor`** to confirm Playwright.

See also [PLAYWRIGHT_VERIFY.md](PLAYWRIGHT_VERIFY.md) (generic smoke + contrast) and [RELIABLE_STATIC_WEB.md](RELIABLE_STATIC_WEB.md) (prompt patterns).