# mAgent next improvement plan (borrow from top local agents)

**Goal:** Keep mAgent’s strengths (fully local, verification-heavy, Windows/small-GPU) and close gaps vs **Aider**, **Cline**, and **OpenHands** without becoming a cloud IDE clone.

**Success bar (unchanged):** edit-repair eval ≥70% fix rate, ≤5% regression (`evals/edit_repair/`, `docs/EVALS.md`).

## Status snapshot

| Area | Borrowed from | Status |
|------|-------------|--------|
| Transactional edits + baseline gates | Aider (diff discipline) + mAgent gates | **Done** — see `CURSOR_BRIEF_EDIT_RELIABILITY.md` harness |
| Fix ledger (`report_issues`) | Cline plan discipline | **Done** — `core/fix_plan.py` |
| **Repo map** (ranked symbols) | Aider repomap | **Done** — `repo_map` + auto-inject |
| Fix-plan first nudge on repair turns | Cline Plan→Act | **Done** — `core/fix_plan_turn.py` |
| Git auto-snapshot after successful turn | Aider git integration | **Done (opt-in)** `MAGENT_GIT_AUTO_SNAPSHOT` |
| MCP tool namespace | Cline / OpenHands | **Done** — `MAGENT_MCP`, [MCP.md](MCP.md) |
| Agent profile YAML | Continue-style config | **Done** — `.local-agent/magent.profile.yaml` |
| MCP per-tool confirm | Cline approvals | **Done** — `MAGENT_MCP_CONFIRM` + `autoApprove` |
| Collapse turn modes → EDIT / EXPLORE | Cline simplicity | **Done** — `MAGENT_HARNESS_SIMPLE_MODES` |
| Compact system prompt + skills | Context tax | **Done** — `MAGENT_COMPACT_SYSTEM_PROMPT` |
| Sandbox shell | OpenHands | **Deferred** — Docker/WSL optional |

---

## Phase 1 — Context + predictability (execute now)

### 1.1 Repo map (`repo_map` tool)

- Rank workspace source files from user prompt + path mentions + symbol overlap.
- Emit compact outlines (reuse `tools/outline.py` rules + Python `ast` for `.py`).
- **Tool:** `repo_map` (ASK-safe); **auto:** `MAGENT_REPO_MAP_AUTO=1` appends map to user message on fix/edit turns.
- Flags: `MAGENT_REPO_MAP`, `MAGENT_REPO_MAP_AUTO`, `MAGENT_REPO_MAP_MAX_CHARS`, `MAGENT_REPO_MAP_MAX_FILES`.

### 1.2 Fix plan before edits

On fix/repair turns, harness suffix: call `report_issues` first (1–5 items), then one issue at a time (`MAGENT_FIX_PLAN`).

### 1.3 Git auto-snapshot (Aider-style, opt-in)

After a **successful** turn with disk edits, optional `git add` touched paths + commit `mAgent: …` when repo is clean enough.
- Default **off:** `MAGENT_GIT_AUTO_SNAPSHOT=0`.
- Requires EDIT permission; never commits protected paths.

---

## Phase 2 — Extensibility (next sprint)

| Item | Notes |
|------|--------|
| **MCP client** (optional) | `MAGENT_MCP=1`, config in `.local-agent/mcp.json`; tools namespaced `mcp__server__tool` |
| **Human agent profile** | Single `magent.profile.yaml`: model, gates, permissions, repo_map budgets |
| **Per-tool policy tiers** | Map Cline buckets → mAgent `READ` / `EDIT` / `FULL` + confirm list |

---

## Phase 3 — Harness simplification (**implemented**)

1. **EDIT / EXPLORE** — `MAGENT_HARNESS_SIMPLE_MODES=1` (default): one step budget for edits (`MAGENT_MAX_HARNESS_EDIT_ITERATIONS`), read budget for explore; legacy regex modes still drive eval flags but not iteration caps.
2. **Fix-plan budget** — +`MAGENT_HARNESS_EDIT_STEPS_PER_ISSUE` per open `report_issues` item.
3. **Gates** — baseline split unchanged; pre-existing smoke/syntax only in user activity summary (`pre_existing_gate_issues`).
4. **Compact prompt** — `MAGENT_COMPACT_SYSTEM_PROMPT=1`; web prose off unless `MAGENT_SYSTEM_PROMPT_WEB_INLINE=1`.
5. **Quiet nudges** — `MAGENT_HARNESS_QUIET_NUDGES=1` drops redundant web-repair batch hints (fix plan + harness suffix replace them).

**Still manual:** `python scripts/run_edit_evals.py --live --runs 3 --write-baseline` to score before/after Phase 3.

---

## Phase 4 — Distribution (optional)

- VS Code task / thin client calling local mAgent (separate repo).
- Publish edit-repair baseline per release tag.

---

## Execution order (this program)

1. Phase 1.1–1.3 (this PR batch) + tests + `pytest` / `ruff`.
2. Live eval baseline commit (numbers before/after).
3. Phase 2 MCP spike behind flag.
4. Phase 3 only when Phase 1 moves fix-rate ≥10 pts or regression drops ≥3 pts.

## References

- [CURSOR_BRIEF_EDIT_RELIABILITY.md](CURSOR_BRIEF_EDIT_RELIABILITY.md)
- [ROADMAP.md](ROADMAP.md)
- [EVALS.md](EVALS.md)
- Aider repomap: https://aider.chat/docs/repomap.html
- Cline Plan & Act: https://docs.cline.bot/core-workflows/plan-and-act