# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""/skills — installed skills and Anthropic's public skills (core/anthropic_skills.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from magent import config
from magent.core import anthropic_skills as anth
from magent.core.skills import discover_skills

_USAGE = (
    "/skills — your skills and Anthropic's public skills",
    "/skills always <name> — use that Anthropic skill without asking",
    "/skills ask <name> — ask again before using it",
    "/skills remove <name> — delete its downloaded copy (downloaded again when you next approve it)",
    "Settings: /settings anthropic_skills on|off · /settings anthropic_skills_auto_approve on|off",
)


def _list(ui: Any, workspace: Path) -> None:
    mine = discover_skills(workspace)
    ui.status(f"Your skills ({len(mine)}):")
    for e in mine:
        ui.status(f"  {e.name} ({e.source}) — {e.description[:100]}")
    if not config.ANTHROPIC_SKILLS:
        ui.status("Anthropic skills: off (/settings anthropic_skills on)")
        return
    always = anth.always_approved()
    mode = "used without asking (all)" if config.ANTHROPIC_SKILLS_AUTO_APPROVE else "asks before use"
    ui.status(f"Anthropic skills — {mode}, used when a request fits:")
    for s in anth.skills():
        state = "always" if s.name in always or config.ANTHROPIC_SKILLS_AUTO_APPROVE else "asks"
        here = " · downloaded" if anth.is_downloaded(s.name) else ""
        ui.status(f"  {s.name} [{state}{here}] — {s.description[:90]}")
    ui.status("More: /skills help")


def handle_skills_command(args: list[str], *, workspace: Path, ui: Any) -> None:
    sub = args[0].lower() if args else "list"
    name = args[1].strip().lower() if len(args) > 1 else ""
    if sub in ("help", "?"):
        for line in _USAGE:
            ui.status(line)
        return
    if sub in ("list", "ls"):
        _list(ui, workspace)
        return
    if sub not in ("always", "ask", "remove", "rm"):
        ui.error(f"Unknown: /skills {sub} — see /skills help")
        return
    skill = anth.get(name) if name else None
    if skill is None:
        ui.error(f"No Anthropic skill {name!r} — see /skills" if name else f"Usage: /skills {sub} <name>")
        return
    if sub == "always":
        anth.set_always(skill.name, True)
        ui.status(f"{skill.name}: used without asking when a request fits.")
    elif sub == "ask":
        anth.set_always(skill.name, False)
        ui.status(f"{skill.name}: asks before use.")
    else:
        anth.remove_download(skill.name)
        ui.status(f"{skill.name}: downloaded copy removed.")
