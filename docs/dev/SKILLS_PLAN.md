# mAgent skills — plan

Maintainer plan for making mAgent useful beyond web and office tasks: scientific and student work,
physics / chemistry / biology / mechanical simulations, human-quality design, full applications and
complex tools. Written 2026-12-24 against `phase-1-package`. Part of [V1_LAUNCH_PLAN.md](V1_LAUNCH_PLAN.md)
(track **S**, runs next to Phases 2–7).

---

## 1. Today

| Area | Today | Consequence |
|------|-------|-------------|
| Content | 25 starter skills in `magent/starter-skills/`, each one `SKILL.md` of ~1.5–3 KB | Web, three.js, games, office files, git, SQL, REST, debug/test only |
| Missing | No science, simulation, mechanical, education, design-direction or full-application skills | `web-design-baseline` gives CSS structure, not a designed look |
| Format | One file per skill; body capped at `MAX_SKILL_BODY_CHARS = 14_000` (`core/skills.py`) | No reference files, scripts or templates loaded on demand |
| Selection | `select_skills()`: name match or English `triggers:` words, `limit=2` per turn | Grows badly past ~30 skills; non-English requests miss |
| Prompt summary | `skills_prompt_summary()` lists the first 24 skills | Already 25 skills — the last one is hidden |
| Checks | Skills only advise; `verify-work` covers web | Nothing proves a simulation is physically correct |
| Seeding | `seed_starter_skills()` copies whole skill folders, already skips `evals/` | Folder layout for multi-file skills is half-ready |

## 2. Principles

1. **Proof over prose.** A skill that produces numbers ships a check (conservation law, analytic solution,
   unit check, known reference value). The check feeds the existing verification gates — same contract as
   today (missing tool = NOTE, not FAIL).
2. **Small first, depth on demand.** `SKILL.md` stays short (≤ ~3 KB) so the 4 GB tier can afford it;
   detail lives in `references/` and is loaded only when the task needs it.
3. **No invented facts.** Physical constants, element data, material properties come from a bundled,
   cited reference file (CODATA, IUPAC, NIST …), never from model memory.
4. **General, not test-specific.** No fixture names or one-project logic in skills or loader.
5. **Measured.** Every new skill has eval fixtures; a skill that lowers the Phase 0 baseline does not land.

---

## 3. Track S1 — Skill system upgrade (M) → with 0.3.x

### S1.1 Multi-file skills
```
magent/starter-skills/physics-sim/
  SKILL.md            # short: when to use, workflow, which reference for what
  references/orbits.md, rigid-body.md, waves.md …
  scripts/check_energy.py, check_against_analytic.py …
  assets/sim-template/ (index.html, js/sim.js, js/ui.js)
  evals/              # not seeded to user dirs (already ignored)
```
- `load_skill` accepts `name/topic` → loads `references/<topic>.md`; plain `name` loads `SKILL.md` and
  lists available references and scripts at the end.
- Per-load cap stays; total skill text per turn gets its own budget (scaled by tier in Phase 4).
- Scripts are run through the normal shell / test tools (same confirmation and safety rules) — no new
  execution path.
- Path checks: topic names resolve only inside the skill folder (test for `..` and absolute paths).

### S1.2 Packs
- Front matter `pack:` (`code`, `web`, `design`, `apps`, `office`, `science`, `education`).
- `skills_prompt_summary()` lists packs with counts and only the skills of packs that fit the request;
  `list_skills` takes an optional `pack` argument. Removes the 24-entry cut-off.

### S1.3 Selection
- Score = name match + triggers + description words + pack fit; keep `needs:` / `packages:` rules.
- Triggers may be in several languages (`triggers:` already accepts any text; add German as first
  second language and a test that non-ASCII matching works).
- Selected-skill limit stays 2 for the compact tier; larger tiers get more in Phase 4.

### S1.4 Skill checks and evals
- Optional front matter `checks:` naming scripts the verify step should run when the skill was used.
- `evals/` per skill: task prompt + fixture workspace + expected check result; runnable through
  `scripts/run_edit_evals.py` (new `--skill` filter).
- `/skills doctor` (or `list_skills` detail) shows missing scripts/references and broken front matter.

### Tests
Loader (topics, traversal guard, caps), pack summary, selection scoring incl. non-English triggers,
seeding of multi-file skills, `checks:` wiring into verification. Existing skill tests stay green.

**Done when:** all 25 current skills still load and select as before; a multi-file pilot skill works
end-to-end on the compact tier.

---

## 4. Track S2 — Pilot skills (M)

Two skills that prove the format before writing the rest:

1. **`simulation-core`** (pack `science`)
   - Workflow: state the model and assumptions → choose units (SI) → choose integrator → implement with a
     fixed time step → add checks → build controls/plots → report limits of the model.
   - References: integrators (Euler vs RK4 vs velocity Verlet / symplectic; stability, step size),
     units and dimensional analysis, constants table (cited), plotting (matplotlib / canvas charts),
     interactive web sim template (canvas, sliders, pause/step/reset, live chart).
   - Scripts: energy / momentum drift check, compare-to-analytic (pendulum small angle, projectile,
     harmonic oscillator, exponential decay), unit sanity check.
2. **`design-direction`** (pack `design`)
   - Workflow: pick a concept from the request (audience, mood, one reference idea) → type pairing →
     palette with contrast check → grid and rhythm → imagery/illustration plan → microcopy → build on
     `web-design-baseline` tokens → screenshot review loop with the existing vision tool → fix → repeat once.
   - References: type pairings, palette recipes, layout patterns (hero, feature, pricing, dashboard),
     "generic AI look" anti-patterns (centered gradient hero, emoji icons, identical cards, filler copy),
     motion, accessibility.
   - Scripts: contrast checker over CSS tokens; layout checks via `verify_runtime` (overflow, tap target
     size, no horizontal scroll at 375 px).

Each pilot gets ≥ 5 eval fixtures and is measured on the compact tier and, after Phase 3, on Claude.

**Done when:** both pilots raise their eval scores vs. no skill, and the compact baseline does not drop.

---

## 5. Track S3 — Skill packs (L, one pack at a time)

Order by expected use. Each pack: short skills + references + check scripts + evals.

| Pack | Skills | Checks |
|------|--------|--------|
| **Physics** | mechanics, rigid bodies, springs and pendulums, orbits / gravity, waves and sound, optics, electromagnetism, simple fluids, heat transfer | energy/momentum drift, analytic comparisons, units |
| **Mechanical** | statics and beams, linkages and gears, simple FEA, parametric CAD (CadQuery, OpenSCAD) | equilibrium sums, deflection vs formula, CAD file builds |
| **Chemistry** | stoichiometry, reaction kinetics and equilibrium (ODE), gas laws, 3D molecule viewer, periodic data | mass balance, equilibrium constant, bundled IUPAC data |
| **Biology** | population models (logistic, Lotka–Volterra), SIR/SEIR, genetics (Punnett, Hardy–Weinberg), enzyme kinetics, neuron models, cellular automata | population conservation, steady states, known curves |
| **Education** | step-by-step explanation, interactive lesson, quiz generator, lab report, math notation (KaTeX), honest citations | answer keys checked by script, no fabricated sources |
| **Design** | design system, components, dashboards, motion, data visualisation, accessibility | contrast, layout checks, screenshot review |
| **Apps** | milestone planning, full-stack app (auth, DB, migrations, tests), desktop apps (Electron, Tauri, PySide), CLI tools, multi-module tools, packaging | test runner gate, build, smoke run |

Overlap with Phase 7 (Python backend, Go service, Rust crate, CLI tool, refactor, "fix failing test"):
those live in the `code` / `apps` packs and are written in Phase 7 with their language check adapters.

---

## 6. Limits (stated in docs)

- Skills improve guidance and checking; they do not make a small model smarter. Largest gains come with
  stronger models (Phases 3–4).
- Simulations are models with stated assumptions, not ground truth. mAgent reports what was checked and
  what was not.
- Scientific accuracy depends on the bundled reference data; sources are cited in each reference file.

## 7. Order and dependencies

```
Phase 1 merged
  → S1 skill system upgrade           (with 0.3.x, independent of Phase 2)
  → S2 pilots: simulation-core, design-direction
  → S3 packs, one at a time          (in parallel with Phases 3–7)
       Physics → Design → Apps → Education → Chemistry → Biology → Mechanical
```
- Phase 4 (tiers) later scales skill budgets and the selection limit per tier.
- Phase 6 (headless) lets skill evals run in CI-like batches.
- Phase 7 adds language check adapters used by the `apps` / `code` packs.
- Docs: `AGENTS.md` and `docs/CLAUDE_CODE_DEVELOPER.md` updated with the skill format in S1.
