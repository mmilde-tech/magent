# mAgent improvement roadmap (trust + local-first)

Positioning: **local coding agent (llama-server + optional VLM) that proves disk changes** — not a Cursor IDE clone.

## Done (this program)

| Item | Notes |
|------|--------|
| Delivery gate | Named paths, index.html, byte hash |
| Read-before-edit | Block blind `edit_file` |
| HTML / DOM smoke | Multi-page, lint, flex orphans |
| Completion panel | Files + gate status + path cross-check |
| Vision policy | Config for small GPU |
| [RELIABLE_STATIC_WEB.md](RELIABLE_STATIC_WEB.md) | 4 GB playbook |
| **`apply_patch` tool** | Unified-diff style surgical edits |
| **Project rules** | `.local-agent/rules.md`, `AGENTS.md`, `.cursorrules` in system prompt |
| **`/status` v2** | Vision hint, trust gates flags, web smoke |
| **Typecheck gate** | `tsc --noEmit` when TS/TSX touched + tsconfig |
| **`outline_file` tool** | Lightweight symbols (HTML/CSS/JS) — no component catalog |
| **Turn budget warnings** | Activity note when iterations run low |
| **Golden trust tests** | Patch + delivery fixtures |
| **ESLint in syntax gate** | Touched `.js`/`.ts` when project has eslint config |
| **Edit preview (opt-in)** | `MAGENT_EDIT_PREVIEW=1` — diff + Apply/Reject before disk write |
| **Chat `/settings`** | List/toggle options; persists `ui_settings.json` (sidebar UI reverted) |
| **LM HTTP retries** | Transient llama/LM Studio HTTP errors — `magent/core/llm_retry.py` |
| **Model profiles** | Per-family prompt/temperature — `magent/core/model_profiles.py` |
| **Relaxed edit_file** | `MAGENT_EDIT_FILE_RELAXED` — whitespace-tolerant matches |
| **Turn gates module** | Syntax/delivery/… — `magent/core/turn_gates.py` |
| **Missing index.html delivery** | Page tasks cannot pass on css/js only |
| **Experimental strict tools** | `MAGENT_LLM_JSON_TOOLS=0` default — see [EXPERIMENTAL_LLM.md](EXPERIMENTAL_LLM.md) |
| **Stability batch (Nov 2026)** | Vision-required default off, context sizing, syntax lint FP fixes, pytest CI, resume safety, OpenAI max_retries=0, think-strip on persist, git commit dirs, `.local-agent/.gitignore` |
| **Tier 2 profiles + gates** | `magent/core/project_profile.py` (static vs Vite), smoke scope/contrast, `read_file` `next_start_line`, web smoke/verify in `turn_gates.py` |
| **Tier 2 leftovers** | `MAGENT_SMOKE_DEV_SERVER`, FakeLLM harness, UI protocol tests |
| **Tier 3 hygiene (partial)** | Windows CI, pinned `pyproject` extras, rotating audit logs, archive suggestions, `.env` read block |
| **Tier 3 batch 2** | `/undo`, project memory touched paths, offline npx, QUICKSTART.md, textual runtime config |
| **llama-server auto-start** | `magent/core/llama_server.py` — `MAGENT_LLAMA_SERVER` + `MAGENT_LLAMA_MODEL`; one terminal, Qwen Coder tool calls — see [LLAMA_SERVER.md](LLAMA_SERVER.md) |
| **i18n gate intents** | `magent/core/intent_signals.py` — paths, HTML/DOM snippets, multilingual edit/page/fix cues |
| **Theme CSS diagnostics** | Duplicate `body.dark-mode`, inverted CSS vars; smoke error + retry nudge with `read_file` plan |
| **Vision bridge** | VLM describes `/attach` for text-only coders — `magent/core/vision_bridge.py`, `MAGENT_VISION_*` |
| **Dual llama auto-start** | Coder :8080 + VLM :8081 — `MAGENT_VISION_LLAMA_MODEL`, `magent/core/llama_server.ensure_all_running` |
| **Vision turn modes** | Image Q&A vs screenshot bug-fix (edit tools) — `intent_signals.user_vision_qa_intent` |
| **Pasted image paths** | Quoted `C:\…\file.png` in task text — `magent/core/image_ref_paths.py` |
| **Vision Q&A routing** | Describe/read intent from user line only (not VLM summary keywords) — `user_message_part` |
| **apply_patch fuzzy** | Blank context, remove-line anchor; ambiguous multi-match refused; read_file window tie-break — `magent/tools/patch_apply.py` |
| **Verify loop guard** | Skip redundant mid-turn smoke; finish when smoke+done — `magent/core/verify_loop_guard.py` |
| **Surgical visual edit** | User-named colors/contrast/UI surfaces ≠ browser QA; 14-step budget — `magent/core/intent_signals.py` |
| **Smoke fix scope** | No invented contrast/transparency fixes; advisory VLM smoke — `magent/core/smoke_guidance.py` |
| **Chat log scroll** | Follow tail only when at bottom; **End** to resume — `CopyableRichLog` |
| **Docs + UI: llama-first** | README, SETUP_GUIDE, QUICKSTART, `/doctor`/`/model`/`/status` use `MODEL_SERVER_NAME`; LM Studio = optional fallback |
| **mAgent Kit** | `magent-kit.json`, `magent/core/kit_config.py`, `kit/setup-kit.ps1`, `bootstrap-llama.ps1`, `Launch-Magent.cmd` — [MAGENT_KIT.md](MAGENT_KIT.md) |
| **SETUP_GUIDE docs** | `setup-guide-docs.js` + `scripts/embed_setup_guide_docs.py` — styled in-page render of key `docs/*.md` |
| **mAgent Desktop** | Separate [magent-desktop](https://github.com/mmilde-tech/magent-desktop) Electron shell; [DESKTOP_EDITION.md](DESKTOP_EDITION.md) + Desktop `SETUP_GUIDE.html` |
| **Stability batch (smoke)** | Contrast audit alpha fix, smoke autofix, `/smokefix`, stale smoke context collapse, step bonus at turn cap |
| **Edit/fix stability** | Web repair turn, read-before-edit auto-peek, re-read loop guard, shell activity log, smoke deferred on fix turns |
| **User file scope** | `magent/core/edit_file_scope.py` — css/js/html only, named paths, forbid types; tool gate + prompts |
| **Reliability Nov 2026** | Default `STATE_DIR` → `.local-agent/`, `clean_dev_state.ps1`, `/server` + auto-recover, Windows shell hints, web duplicate-script fix — [STABILIZATION.md](dev/STABILIZATION.md) |
| **Skills + step runtime (Nov 2026)** | `starter-skills/`, `list_skills` / `load_skill` / `update_plan`, `magent/core/step_trace.py` + sidebar timeline, `step-events.jsonl` (`MAGENT_STEP_TRACE`) |
| **llama structured tools (Nov 2026)** | `MAGENT_LLAMA_STRUCTURED_TOOLS`, `grammars/tool-calls.gbnf`, required-arg guard — [EXPERIMENTAL_LLM.md](EXPERIMENTAL_LLM.md) |
| **Runtime verify (Nov 2026)** | `verify_runtime` tool + `.local-agent/runtime-verify.yaml` gate — [RUNTIME_VERIFY.md](RUNTIME_VERIFY.md) |
| **Smoke contrast trust** | Gradient-safe contrast audit; **NOTE — not measured** vs FAIL — [PLAYWRIGHT_VERIFY.md](PLAYWRIGHT_VERIFY.md) |
| **Public preview 0.2.0 (24 Dec 2026)** | Apache-2.0 + NOTICE, CONTRIBUTING/SECURITY/CoC/CHANGELOG, issue templates, maintainer plans → `docs/dev/`, Figma helpers → `integrations/figma/` |
| **1.0 Phase 1 — package restructure (Dec 2026)** | One `magent` package (`python -m magent`, PyPI `magent-agent`), per-user state dir + one-time copy (`magent/paths.py`), legacy import shim for Desktop (`magent/_legacy_imports.py`), wheel CI job — [V1_LAUNCH_PLAN.md](dev/V1_LAUNCH_PLAN.md) §Phase 1 |
| **1.0 Phase 2 — platform layer (Dec 2026)** | All OS-specific code in `magent/platform/` (guard test), POSIX shell safety parity, macOS in CI — 0.3.1 |
| **One-command install + `magent setup` (Dec 2026)** | `install.ps1` / `install.sh`, hardware probe, verified llama.cpp + model download, `config.toml`, `magent doctor` — [INSTALL.md](INSTALL.md) — 0.3.2 |
| **Stream verbose** | `/verbose` + `stream_verbose` in `/settings`; `MAGENT_STREAM_VERBOSE` |

## Next (planned)

See **[NEXT_IMPROVEMENT_PLAN.md](dev/NEXT_IMPROVEMENT_PLAN.md)** (maintainer phases and status).

**1.0 launch plan** (packaging, cross-platform, providers incl. Claude, hardware tiers, headless, launch): **[V1_LAUNCH_PLAN.md](dev/V1_LAUNCH_PLAN.md)**.

| Tier | Focus |
|------|--------|
| **1a** | `repo_map` tool + auto-inject; fix-plan turn suffix; optional `MAGENT_GIT_AUTO_SNAPSHOT` |
| **1b** | Live edit-repair baselines (`--live --write-baseline`) |
| **2** | MCP servers (local + remote, browser sign-in, Desktop panel) + profile YAML — shipped, [MCP.md](MCP.md) |
| **3** | Harness EDIT/EXPLORE + compact prompt — shipped (`MAGENT_HARNESS_SIMPLE_MODES`) |
| **3b** | Live edit-repair baseline after Phase 3 |

## Later (deferred on purpose)

| Item | Why deferred |
|------|----------------|
| Optional cloud fallback | API keys, billing, security review |
| VS Code / Cursor extension | Separate repo, large surface |
| Local embeddings index | VRAM on 4 GB |
| Full IDE-style diff viewer | Basic preview via `MAGENT_EDIT_PREVIEW` |
| Session replay export | After loop tests exist |
| Planner → executor split | UX design |

## Principles

1. Verify **paths and bytes**, not widget names.
2. Prefer **patches** over whole-file `edit_file`.
3. **read → patch/edit → gate → completion** every turn.
4. Document honest limits (model size, no built-in IDE).

See [TRUST_AND_VERIFICATION.md](TRUST_AND_VERIFICATION.md).