# Security policy

mAgent runs a language model that can read files, edit files and run shell commands on your machine.
Security reports are taken seriously.

## Reporting a vulnerability

**Do not open a public issue.** Report privately through GitHub:
**Security** tab of this repository → **Report a vulnerability**.

Please include:

- mAgent version (or commit) and how you run it (Textual, classic, Desktop)
- Permission mode (`read-only`, `edit`, `full`, `autonomous`) and relevant `/settings`
- Steps to reproduce — ideally a prompt or a small workspace that triggers the problem
- What happened and what you expected

You will get an acknowledgement within **7 days**. Please give us reasonable time to fix the problem
before disclosing it.

## Supported versions

| Version | Supported |
|---------|-----------|
| 0.2.x (public preview) | Yes |
| older | No — please update |

## In scope

- Escaping the workspace (reads or writes outside it without the approval prompt)
- Bypassing protected paths (`.env`, `.git`, MCP and verify config files)
- Shell commands running without the confirmation the permission mode requires
- Bypasses of the exfiltration guard (`security/shell_exfil.py`) or the autonomous-mode policy
  (`security/autonomous.py`)
- Prompt injection from files, web pages, tool output or MCP servers that leads to one of the above
- MCP: tools running without approval, token leaks
- Secrets written to sessions, logs or backups

## Out of scope

- Anything the user explicitly allowed (for example a shell command approved with **Allow**)
- What a model says or writes when its output is not executed
- Problems in third-party models, llama.cpp, LM Studio, MCP servers or other dependencies — please report
  those upstream (tell us too if mAgent should defend against them)

Background: [docs/SHELL_SAFETY.md](docs/SHELL_SAFETY.md),
[docs/TRUST_AND_VERIFICATION.md](docs/TRUST_AND_VERIFICATION.md), [docs/MCP.md](docs/MCP.md).
