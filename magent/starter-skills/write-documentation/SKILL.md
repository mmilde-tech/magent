---
name: write-documentation
description: Write README files, user guides, API docs, docstrings and changelogs that match the real code.
triggers: documentation, document the, write docs, readme, docstring, api docs, user guide, how-to guide, changelog, jsdoc, comments to the code
version: 1.0.0
---

# write-documentation

## Read first, then write
- Find the facts in the code, not from memory: entry points, CLI flags (`--help` output), config/env
  names, public functions (`outline_file`), scripts in `package.json`/`pyproject.toml`, existing docs.
- Every command, flag, path and option you write must exist. Run the commands you document when shell is
  allowed and paste real output (shortened) instead of invented output.

## README shape (adapt, do not pad)
1. Name + one sentence: what it is and who it is for.
2. Quick start: install + the one command that shows it working.
3. Usage: the 3–5 most common tasks, each with a copy-paste example.
4. Configuration: table of options (name · default · what it does).
5. Development: how to run tests. 6. License line if the project has a licence file.

## Style
- Short sentences, active voice, second person ("Run …"). One idea per paragraph.
- Code blocks with a language tag. Placeholders look like `<your-key>`, never real-looking secrets.
- Keep existing docs' tone, headings and terminology; change only what the task needs.
- Docstrings: the convention already in the project (Google / NumPy / reST, JSDoc). Say what the function
  returns and raises; skip restating the name ("Gets the user" on `get_user`).
- Changelog: Keep a Changelog sections (Added / Changed / Fixed / Removed), user-facing wording.

## Check
Re-read the doc against the code once: paths exist (`list_directory`), flags appear in `--help`, examples
run. Fix anything that does not match before reporting.
