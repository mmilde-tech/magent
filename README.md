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

**Public preview 0.4.1** · 26 December 2026 · Created and developed by **M.Milde** · [Apache-2.0](#license)

You describe what you want ("fix the menu on my website", "add a dark mode", "why does this crash?"),
and mAgent reads your project, makes the changes, and **checks its own work** before it tells you it is done.

## Why mAgent?

- **Private** — local by default: the AI model runs on your computer and your code never leaves it.
  Other servers or cloud models only if you add them ([providers](docs/PROVIDERS.md)), after a clear notice.
- **Internet only as you allow** — one switch: **off** (private, nothing goes online), **ask** (default: you
  approve each web search, page, git push or download, and see exactly what is sent) or **on**. Change it any
  time with `/internet` or the Desktop header button ([privacy](docs/PRIVACY.md)).
- **Honest** — mAgent does not just say "fixed": it checks the files it changed (and, for web pages, opens
  them in a hidden browser). If something is still broken, it keeps working or tells you.
- **Safe** — it only changes files in the folder you choose, asks before running commands, and never
  touches passwords and keys in `.env` files.
- **Undo** — every change is backed up. Type `/undo` to take back the last step.
- **Free** — open source (Apache-2.0). No account, no subscription.

## What you need

- **Windows 10 or 11**, or **Linux** (Ubuntu, Debian, Fedora, Arch …). **macOS** (Apple Silicon) works as a preview.
- **Python 3.11 or newer.** The Windows installer offers to install it for you.
- **Enough memory for the AI model.** Setup looks at your computer and picks a model that fits, then
  downloads it for you (see [The AI model](#the-ai-model)):

  | Your computer | Model setup picks | Download |
  |---------------|-------------------|----------|
  | 8 GB RAM | Qwen2.5-Coder-3B (simple edits) | 1.8 GB |
  | 16 GB RAM | Qwen2.5-Coder-7B | 4.4 GB |
  | 24 GB RAM or more (Mac: 32 GB) | Qwen3-Coder-30B — the strongest | 17 GB |

  A graphics card (GPU) makes it much faster, but is not required. mAgent lets llama.cpp spread the model
  over your GPU and RAM automatically.

## Install (one command, about 10 minutes)

**Windows** — open **PowerShell** and paste:

```powershell
irm https://raw.githubusercontent.com/mmilde-tech/magent/main/install.ps1 | iex
```

**Linux / macOS** — open a **terminal** and paste:

```sh
curl -fsSL https://raw.githubusercontent.com/mmilde-tech/magent/main/install.sh | sh
```

The installer puts mAgent in its own folder (no administrator rights, nothing else on your computer is
changed), adds the `magent` command, and then runs **`magent setup`**, which:

1. looks at your computer (memory, graphics card),
2. downloads the matching official [llama.cpp](https://github.com/ggml-org/llama.cpp) build that runs the model,
3. downloads a model that fits (you can pick another one or use a `.gguf` file you already have),
4. saves the settings. Every download is checked against its published checksum.

Prefer to read the script first? Download [`install.ps1`](install.ps1) / [`install.sh`](install.sh), look at it,
and run it from the downloaded folder. Already have a git checkout? Run `./install.sh` or
`powershell -ExecutionPolicy Bypass -File install.ps1` inside it.

**Check your install** at any time: `magent doctor`. **Change the model:** `magent setup` again.
Already using [LM Studio](https://lmstudio.ai/)? mAgent can use it instead — see [docs/QUICKSTART.md](docs/QUICKSTART.md).
Portable USB-stick install (Windows): [docs/MAGENT_KIT.md](docs/MAGENT_KIT.md). Full guide: [docs/INSTALL.md](docs/INSTALL.md).

## The AI model

**You do not need to download a model yourself.** The install command does it: `magent setup` suggests the
model from the table above, you confirm (or pick another), and it downloads the file from
[Hugging Face](https://huggingface.co/). This download is most of the 10 minutes.

- **Where it goes:** Windows `%LOCALAPPDATA%\mAgent\models`, Linux `~/.local/share/magent/models`,
  macOS `~/Library/Application Support/mAgent/models` (change with `--models-dir` or `MAGENT_DATA_DIR`).
- **Another model from the list:** `magent setup --model 3b` (or `7b`, `30b`).
- **Your own `.gguf` file:** `magent setup --model C:\path\to\model.gguf`.
- **Already use LM Studio, Ollama, another server or Claude?** mAgent can use them instead of, or next to,
  the local model — always optional, with a clear notice before anything goes online.
  See [docs/PROVIDERS.md](docs/PROVIDERS.md) and `magent provider list`.

## Use it

1. Open a terminal **in your project folder** (the folder with your website or code) and type:

   ```sh
   cd my-site
   magent
   ```

   The first start takes a minute or two (it loads the model).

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

**Screenshots:** copy a screenshot (Windows: Win+Shift+S · macOS: Cmd+Ctrl+Shift+4) and press **F2** to attach it — for example *"make my page
look like this"*. This needs an optional second model; see [docs/QUICKSTART.md](docs/QUICKSTART.md#screenshots-text-only-coder).

## Prefer a normal window?

**mAgent Desktop** is the same assistant in a desktop app with buttons and menus:
[download and guide](https://github.com/mmilde-tech/magent-desktop).

## Status: public preview

mAgent works on **Windows** and **Linux** with models on your own computer; **macOS** (Apple Silicon) is in
preview. Nothing is sent to the internet while you work (setup downloads llama.cpp and the model once).

Optional model sources besides the local model: **LM Studio**, **Ollama**, OpenAI-compatible servers and
**Claude** (also via Amazon Bedrock / Google Vertex) — see [providers](docs/PROVIDERS.md).

Coming next: a headless mode for scripts and CI, and checks for more languages. See the [roadmap](docs/ROADMAP.md).

Found a problem or have an idea? [Open an issue](https://github.com/mmilde-tech/magent/issues) — reports
about which models work well on which computers are especially welcome.

## More help

| I want to… | Read |
|------------|------|
| Set up step by step | [Install guide](docs/INSTALL.md) · [Quick start](docs/QUICKSTART.md) · [Kit](docs/MAGENT_KIT.md) · [SETUP_GUIDE.html](SETUP_GUIDE.html) |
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
