<!--
  Copyright (c) 2026 M.Milde <m.milde@gmail.com>
  mAgent — local coding agent
  SPDX-License-Identifier: Apache-2.0 — See LICENSE and NOTICE.
-->

<p align="center">
  <img src="magent.png" alt="mAgent — local coding agent" width="320">
</p>

# mAgent

**An AI coding assistant that runs on your own computer.**

**Public preview 0.2.0** · 24 December 2026 · Created and developed by **M.Milde** · [Apache-2.0](#license)

You describe what you want ("fix the menu on my website", "add a dark mode", "why does this crash?"),
and mAgent reads your project, makes the changes, and **checks its own work** before it tells you it is done.

## Why mAgent?

- **Private** — the AI model runs on your computer. Your code and your questions never leave it.
- **Honest** — mAgent does not just say "fixed": it checks the files it changed (and, for web pages, opens
  them in a hidden browser). If something is still broken, it keeps working or tells you.
- **Safe** — it only changes files in the folder you choose, asks before running commands, and never
  touches passwords and keys in `.env` files.
- **Undo** — every change is backed up. Type `/undo` to take back the last step.
- **Free** — open source (Apache-2.0). No account, no subscription.

## What you need

- **Windows 10 or 11**
- **Python 3.11 or newer** — from [python.org](https://www.python.org/downloads/) (tick **"Add python.exe to PATH"** during setup)
- **An AI model file** (a `.gguf` file, downloaded once — see step 4 below)
- **Enough memory for the model.** More memory = a stronger model = better results:

  | Your computer | Model to start with |
  |---------------|---------------------|
  | about 16 GB RAM | [Qwen2.5-Coder-7B](https://huggingface.co/unsloth/Qwen2.5-Coder-7B-Instruct-GGUF) |
  | 24 GB RAM or more | [Qwen3-Coder-30B](https://huggingface.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF) (Q4 version, ~18 GB download) |

  A graphics card (GPU) makes it much faster, but is not required.

## Install (about 15 minutes)

1. **Make a folder** for mAgent, for example `C:\magent-kit`. Use a path **without spaces**.

2. **Download mAgent** into `C:\magent-kit\magent`:
   on GitHub click **Code → Download ZIP**, unzip it, and rename the folder to `magent`
   — or, if you use git: `git clone https://github.com/mmilde-tech/magent.git C:\magent-kit\magent`

3. **Run the setup.** Open **PowerShell** in `C:\magent-kit\magent` and run these two lines:

   ```powershell
   powershell -ExecutionPolicy Bypass -File kit\setup-kit.ps1
   powershell -ExecutionPolicy Bypass -File kit\bootstrap-llama.ps1
   ```

   The first creates the folders, the second downloads the program that runs the AI model (llama.cpp).

4. **Add the model.** Download a model file from the table above and put the `.gguf` file into
   `C:\magent-kit\models\coder\`.

5. **Make the `magent` command available.** Double-click **`install-cli.bat`** in the `magent` folder.

6. **Close PowerShell and open a new one.** Done.

Full step-by-step guide with pictures: open [`SETUP_GUIDE.html`](SETUP_GUIDE.html) in your browser.
Already using [LM Studio](https://lmstudio.ai/)? mAgent can use it instead — see [docs/QUICKSTART.md](docs/QUICKSTART.md).

## Use it

1. Open PowerShell **in your project folder** (the folder with your website or code) and type:

   ```powershell
   cd C:\projects\my-site
   magent
   ```

   The first start takes a few minutes (it installs what it needs and loads the model).

2. **Type what you want** in plain words, for example:
   - *"The contact form does not send. Find out why and fix it."*
   - *"Make the header sticky and add a dark mode switch."*
   - *"Explain what this project does."*

3. mAgent shows each file it reads and changes, and a summary at the end.

**Three ways to work:**

| Mode | Command | What it does |
|------|---------|--------------|
| **Act** (default) | `/act` | Makes changes to your files |
| **Ask** | `/ask` | Only reads and answers — changes nothing |
| **Plan** | `/plan` | Writes a plan first, without touching anything |

**Useful commands:** `/help` all commands · `/undo` take back the last step · `/diff index.html` show what changed in a file ·
`/settings` options · `/exit` quit (or **Ctrl+Shift+Q**)

**Screenshots:** copy a screenshot (Win+Shift+S) and press **F2** to attach it — for example *"make my page
look like this"*. This needs an optional second model; see [docs/QUICKSTART.md](docs/QUICKSTART.md#screenshots-text-only-coder).

## Prefer a normal window?

**mAgent Desktop** is the same assistant in a desktop app with buttons and menus:
[download and guide](https://github.com/mmilde-tech/magent-desktop).

## Status: public preview

This is the first public version. It works on **Windows** with models on your own computer.

Coming next: **macOS**, more model sources (**Ollama**, **Claude** and other online models — always optional),
one-command install, and automatic tuning for your hardware. See the [roadmap](docs/ROADMAP.md).

Found a problem or have an idea? [Open an issue](https://github.com/mmilde-tech/magent/issues) — reports
about which models work well on which computers are especially welcome.

## More help

| I want to… | Read |
|------------|------|
| Set up step by step | [SETUP_GUIDE.html](SETUP_GUIDE.html) · [Quick start](docs/QUICKSTART.md) · [Kit](docs/MAGENT_KIT.md) |
| Choose or configure the model | [Model setup (llama-server)](docs/LLAMA_SERVER.md) |
| See everything mAgent can do | [Full feature list](docs/FEATURES.md) |
| Change settings | [Configuration](docs/CONFIGURATION.md) |
| Understand the safety rules | [Shell safety](docs/SHELL_SAFETY.md) · [Trust & verification](docs/TRUST_AND_VERIFICATION.md) |
| Connect other apps (MCP) | [MCP servers](docs/MCP.md) |
| Report a security problem | [SECURITY.md](SECURITY.md) |
| Help develop mAgent | [CONTRIBUTING.md](CONTRIBUTING.md) · [Developer reference](docs/CLAUDE_CODE_DEVELOPER.md) |

## License

mAgent is free and open source under the **[Apache License 2.0](LICENSE)**.

**mAgent is created and developed by M.Milde.** If you share mAgent or a version you changed, keep the
[NOTICE](NOTICE) file with it — it carries this credit. A changed version may say it is *based on mAgent by
M.Milde*, but must not call itself the official mAgent.

## Acknowledgements

mAgent is built with help from friends and from AI tools like [Cursor](https://cursor.com) and [Claude](https://claude.com).
