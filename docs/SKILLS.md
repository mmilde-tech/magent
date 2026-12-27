# Skills

A skill is a `SKILL.md` instruction pack. When a request fits a skill, mAgent adds it to that request automatically
— no command needed.

| Kind | Where | Used |
|------|-------|------|
| Your skills | `<workspace>/.local-agent/skills/<name>/SKILL.md` (this project), `<state>/skills/<name>/` (all projects) | automatically, by their `triggers:` words |
| Starter skills | bundled with mAgent, copied into the folders above | automatically |
| Anthropic's public skills | [github.com/anthropics/skills](https://github.com/anthropics/skills) | automatically, **after you approve them** |

## Anthropic's public skills

mAgent knows 14 of them: `docx`, `pdf`, `pptx`, `xlsx`, `frontend-design`, `webapp-testing`, `mcp-builder`,
`skill-creator`, `algorithmic-art`, `canvas-design`, `theme-factory`, `internal-comms`, `slack-gif-creator`,
`claude-api`. (Left out: skills about Claude itself or claude.ai — `academy-guide`, `discernment-nudge`,
`web-artifacts-builder`, `brand-guidelines` — and `doc-coauthoring`, which has no license file.)

When your request fits one — *"make a PowerPoint about our roadmap"* → `pptx` — mAgent asks before using it:

- **Yes** — use it for this request (asks again next time)
- **Always** — use it from now on without asking (undo: `/skills ask pptx`)
- **No** — not in this session

On first use the skill is downloaded from GitHub (internet switch applies: **off** means only skills downloaded
before are used). mAgent pins one exact version and checks every file against the SHA-256 in its catalog — a file
that differs is refused. The skill folder can then be read by the agent (for the skill's reference files and
scripts); its shell commands and package installs still ask as usual.

When an Anthropic skill is used, it replaces the starter skill for the same topic (e.g. `pptx` instead of
`powerpoint-slides`), so the request stays small. A long `SKILL.md` is cut at 14,000 characters; the agent is told
where to read the rest.

These skills were written for Claude's own sandbox. Some expect packages there to be preinstalled (`pptxgenjs`,
`openpyxl`, …) — mAgent tells the agent so, and installing asks you.

### Commands and settings

```text
/skills                     your skills, and each Anthropic skill: [asks] or [always], downloaded or not
/skills always <name>       use it without asking
/skills ask <name>          ask again before using it
/skills remove <name>       delete the downloaded copy
```

| Setting | Env | Default |
|---------|-----|---------|
| `/settings anthropic_skills` | `MAGENT_ANTHROPIC_SKILLS` | on |
| `/settings anthropic_skills_auto_approve` — use every fitting one without asking | `MAGENT_ANTHROPIC_SKILLS_AUTO_APPROVE` | off |

Autonomous mode never asks: it uses only skills you set to *Always*.

### For developers

The catalog `magent/skill_catalog/anthropic.json` (descriptions, trigger words, replaced starter skill, every file
with size + SHA-256, pinned commit) is made by `scripts/update_anthropic_skills.py` from a clone; trigger words and
the chosen skills live in that script. To move to a newer version: clone, run the script, review the skills' diff,
commit the catalog. Code: `magent/core/anthropic_skills.py`, `magent/interface/skill_commands.py`, used in
`core/turn_setup.setup_turn`.
