# Primary setup: Qwen Coder + llama-server (one terminal)

**Windows shortcut:** use the portable **[mAgent Kit](MAGENT_KIT.md)** (`magent-kit.json`, `kit\bootstrap-llama.ps1`) instead of manual `setx` paths below.

This is the **recommended** way to run mAgent. mAgent starts **llama-server** (llama.cpp) for the coding model. You open **one** terminal in your project folder, type `magent`, and that is it — no LM Studio process while you work.

**Why llama-server?** Qwen **Coder** models emit tool calls in a format LM Studio often mishandles; llama-server matches what mAgent expects for `edit_file`, `apply_patch`, and related tools.

**Optional second server:** set **`MAGENT_VISION_LLAMA_MODEL`** for screenshots — VLM on **:8081**, coder stays on **:8080**.

**LM Studio** is still handy to **download** GGUF files. **Alternative backend:** omit llama env vars and run LM Studio on `:1234` instead ([QUICKSTART.md](QUICKSTART.md) § C).

---

## What you need

- Pick a **coder GGUF** that fits your RAM/VRAM. mAgent is **model-agnostic**: any tool-friendly build llama.cpp loads can work; run **`/model audit`** after download. Common picks:
  - **~16 GB:** [Qwen2.5-Coder-7B (GGUF)](https://huggingface.co/unsloth/Qwen2.5-Coder-7B-Instruct-GGUF)
  - **~24 GB+:** [Qwen3-Coder-30B (GGUF)](https://huggingface.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF)
  - **~24 GB (newer):** [Qwen4-35B-A3B UD-IQ4_XS](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-IQ4_XS) — download **both** split files; start llama with the `00001-of-00002` path
- About **18 GB of free disk space** for the model file.
- mAgent already installed (see [QUICKSTART.md](QUICKSTART.md)).

---

## One-time setup

### Step 1 — Download llama.cpp

1. Open <https://github.com/ggml-org/llama.cpp/releases> and click the newest release.
2. Under **Assets**, download **both** files:
   - `llama-…-bin-win-cuda-12.4-x64.zip`
   - `cudart-llama-bin-win-cuda-12.4-x64.zip`

   No NVIDIA graphics card? Download `llama-…-bin-win-vulkan-x64.zip` instead.

   Older NVIDIA cards (GTX 10xx, e.g. 1050 Ti) need the **cuda-12.x** files — the **cuda-13** files do not support them. Do **not** take the plain `…-bin-win-cpu-x64.zip`: it never uses the graphics card.
3. Unzip **both** into the **same** folder, for example `C:\llama`.
4. Check that it works. Open PowerShell and type:

   ```powershell
   C:\llama\llama-server.exe --version
   ```

   You should see a version number. Then check that it sees your graphics card:

   ```powershell
   C:\llama\llama-server.exe --list-devices
   ```

   It should list `CUDA0` (or `Vulkan0`) with your card's name. `(none)` means you have the CPU-only files — download the CUDA zips again.

### Step 2 — Download the coder model

**Option A — LM Studio (easiest download UI)**

1. Open LM Studio and search for **Qwen3-Coder-30B-A3B-Instruct-GGUF**.
2. Pick the one from **unsloth** and download the **Q4_K_S** (or **Q4_K_M**) version.
3. When the download is finished, **close LM Studio** so it does not hold GPU/RAM.

**Option B — Hugging Face (browser or CLI)**

Download the coder `.gguf` into any folder (e.g. `E:\models\`).

> mAgent only needs the **path** to the `.gguf` — LM Studio does not need to stay running.

**Security:** download coder GGUFs from **known repos** (e.g. [Qwen3 Coder](https://huggingface.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF), [Qwen4-35B-A3B](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF), Qwen official, or established quantizers). Avoid random “obliterated” merges for agent use. After setup, run **`/model audit`** in mAgent (metadata + optional SHA256 vs `magent/security/model_fingerprints.json`). Keep llama on **127.0.0.1** — do not bind `0.0.0.0` unless you use authenticated remote access.

### Step 3 — Find where the model file is

Copy this into PowerShell and press Enter:

```powershell
Get-ChildItem -Recurse -Filter "*Coder*.gguf" "$env:USERPROFILE\.lmstudio\models" | Select-Object FullName
```

It prints the full path of the file. It usually looks like this:

```
C:\Users\YOUR-NAME\.lmstudio\models\unsloth\Qwen3-Coder-30B-A3B-Instruct-GGUF\Qwen3-Coder-30B-A3B-Instruct-Q4_K_S.gguf
```

Nothing printed? Open LM Studio → **My Models** to see which folder it uses.

### Step 4 — Tell mAgent where the two files are

Run these two lines in PowerShell. Replace the paths with **your** paths from Step 1 and Step 3:

```powershell
setx MAGENT_LLAMA_SERVER "C:\llama\llama-server.exe"
setx MAGENT_LLAMA_MODEL "C:\Users\YOUR-NAME\.lmstudio\models\unsloth\Qwen3-Coder-30B-A3B-Instruct-GGUF\Qwen3-Coder-30B-A3B-Instruct-Q4_K_S.gguf"
```

Then **close every PowerShell window** and open a new one. Windows only gives new windows the new settings.

---

## Every day

1. Open **one** PowerShell window in your project folder.
2. Type **`magent`** (from that project directory). Optional elsewhere: `magent -w "C:\projects\my-site"`.
3. Wait a few seconds. You will see:

   ```
   [mAgent] Starting llama-server with Qwen3-Coder-30B-A3B-Instruct-Q4_K_S.gguf …
   [mAgent] Loading model(s) …
   [mAgent] Coder model ready.
   [mAgent] Vision model ready.
   ```

4. mAgent opens. The sidebar says **Connection: llama-server online** and the model name contains **qwen3-coder**. With vision env set, **`/status`** shows the vision bridge on **:8081**.
5. Work as usual. While the model works, the status bar shows what it is doing:
   - **Reading prompt 45% (3.1k/6.9k tok)** — the model is reading your task and the project context (like "Processing prompt" in LM Studio).
   - **~120 out · 9.5 tok/s** — the model is writing its answer.
   - When it finishes, a line like `llama-server — 312 tok · 41.0s · 9.4 tok/s · TTFT 8.2s · prompt 180 tok/s` shows the exact speeds.
   - Type **`/doctor`** anytime — **online/offline** for coder **:8080**.
   - Type **`/server`** if the coder dies mid-session (no need to quit mAgent). **`/server restart`** forces a full restart.
   - Type **`/serverlog`** (or `/serverlog 80`) to see the server's own log, even while the model is busy.
6. Quit with **Ctrl+Shift+Q** (or `/exit`). The model stops too and your memory is free again. Closing the window with the **X** also stops it.

That is all — no LM Studio, no second window.

---

## If something goes wrong

| What you see | What to do |
|--------------|------------|
| `llama-server not found` | The path in Step 4 is wrong. Run Step 4 again with the correct path to `llama-server.exe`. |
| `Model file not found` | The model path is wrong, or the model was deleted in LM Studio. Redo Step 3 and Step 4. |
| `llama-server stopped while loading` | mAgent shows the last lines of the log. "out of memory" means the model does not fit — close other programs, or lower the context (see below). |
| It starts, but answers are very slow | Normal for the first answer. If it stays slow, see "Make it faster" below. |
| Still uses the old model from LM Studio | You did not open a **new** window after Step 4. Close all PowerShell windows and try again. |
| Want to read the full server log | Open `.local-agent\llama-server.log` inside the mAgent folder, or type `/serverlog` in mAgent. |
| `/doctor` shows **offline** after a long turn or `/new` | The coder on `:8080` crashed; `/new` only clears chat. Type **`/server`** (or **`/server restart`**) without quitting mAgent, wait for **online**, then resend. |

### Make it faster or use less memory

`magent setup` writes launch settings that fit your computer into `config.toml`. Without them, mAgent starts
llama-server with these defaults (**`n_ctx` 49152**; power **65536**; low-memory **24576** via `MAGENT_LOW_MEMORY=1`):

```
--jinja --load-mode none -c 49152 -fa auto -ctk q8_0 -ctv q8_0 --top-p 0.8 --top-k 20 --repeat-penalty 1.05
```

There is no `-ngl` / `--n-cpu-moe` on purpose: current llama.cpp builds **fit** the model to your GPU and RAM
automatically (`--fit`, on by default) — GPU layers first, MoE experts in RAM when the card is small. Set them
yourself only if you know your card needs something else (older llama.cpp builds without `--fit` need them).

To change them, set `MAGENT_LLAMA_ARGS` with **all** settings you want (it replaces the whole line, so always keep `--jinja` and `--load-mode none`):

```powershell
setx MAGENT_LLAMA_ARGS "--jinja --load-mode none -c 8192 -ngl 99 --n-cpu-moe 44 -fa on -ctk q8_0 -ctv q8_0 --top-p 0.8 --top-k 20 --repeat-penalty 1.05"
```

- **`--load-mode none`** loads the model into memory once. Without it, this model can take up the RAM **twice** and Windows starts swapping to disk, which makes everything very slow.

- **`-c`** is how much text the model can remember at once. Lower (8192) = less memory. Default **49152** suits 32 GB RAM + Qwen Coder; **65536** with `MAGENT_POWER_PROFILE=1`; **24576** with `MAGENT_LOW_MEMORY=1` (watch Task Manager). If llama-server runs out of memory while loading, mAgent starts it again with half the `-c` (not below 8192, at most twice) and tells you the value that worked — put that in `MAGENT_LLAMA_ARGS` to keep it.
- **`--n-cpu-moe`** (only if you set it yourself) is how much of the model stays in normal RAM instead of the graphics card. Lower = more on the graphics card = faster, but too low gives "out of memory". On a 4 GB card, try 44, then 40. Leave it out to let llama.cpp decide.

Open a new window after changing it.

### mAgent chat context (separate from `-c`)

mAgent sizes how much conversation + tool output it keeps from the server’s **n_ctx** (read from llama-server `/props`). With **24k** `n_ctx`, expect about **~19k tokens** of chat budget automatically (no env var needed). Override with `MAGENT_PROMPT_BUDGET_TOKENS` only if you want a fixed cap.

### Longest reply

One model reply may use up to a quarter of the context, at least 8192 and at most **16384** tokens. Below about 40k context it is an eighth. `MAGENT_LLM_MAX_TOKENS` changes the upper limit; raising it only helps when the context is large enough.

When a reply hits the limit while writing a **new** file, the finished lines are saved and the model continues the file. An existing file is left as it was.

### Power profile (long edits, Qwen Coder on 32 GB RAM)

Turn on larger defaults (50 tool steps per turn, **32k** server context, wider tool output before trim):

```powershell
setx MAGENT_POWER_PROFILE 1
setx MAGENT_MAX_AGENT_ITERATIONS 50
setx MAGENT_LLAMA_ARGS "--jinja --load-mode none -c 65536 -ngl 99 --n-cpu-moe 48 -fa on -ctk q8_0 -ctv q8_0 --top-p 0.8 --top-k 20 --repeat-penalty 1.05"
```

Open a **new** terminal and restart mAgent. mAgent drops a fixed `MAGENT_PROMPT_BUDGET_TOKENS` if set — let auto-sizing use the full `n_ctx` instead.

| Setting | Normal default | Power profile |
|---------|------------------|---------------|
| Steps / turn | 40 | 50 (or set `MAGENT_MAX_AGENT_ITERATIONS` up to 60 in `/settings`) |
| Read-only cap | 20 | 24 |
| llama `-c` (if no `MAGENT_LLAMA_ARGS`) | 49152 (`MAGENT_LOW_MEMORY=1` → 24576) | 65536 |
| Chat budget | auto ≈ `n_ctx − reserve − max_out` | same, wider window |

If llama-server is slow, OOMs, or the GPU sits at 100% with tiny free VRAM, step down: `-c 24576` or `-c 16384`. **`/clear`** still trims a huge session instantly.

---

## Coder + vision (two llama-servers, one terminal)

Qwen Coder cannot see pixels. mAgent uses a **vision bridge**: a VLM describes the image once; the coder gets **text** (layout, labels, bugs). You keep the **30B coder** for tools; a **small VLM** (e.g. Qwen2.5-VL-3B) handles screenshots.

When you set **`MAGENT_VISION_LLAMA_MODEL`**, mAgent can start a **second** `llama-server` on port **8081** (coder stays on **8080**). It loads only when a message has an image attached, and unloads as soon as the image is described, so the coder keeps the memory the rest of the time.

### Download the VLM (llama.cpp, not LM Studio required)

1. From [lmstudio-community/Qwen2.5-VL-3B-Instruct-GGUF](https://huggingface.co/lmstudio-community/Qwen2.5-VL-3B-Instruct-GGUF) (or LM Studio Discover) download:
   - `Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf`
   - `mmproj-model-f16.gguf` (required — same folder)
2. Point mAgent at the main `.gguf` (mmproj auto-detected beside it).

**One-time env** (paths are examples — use yours):

```powershell
setx MAGENT_VISION_LLAMA_MODEL "E:\models\Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf"
```

If `mmproj-model-f16.gguf` sits in the **same folder**, mAgent finds it automatically. Otherwise:

```powershell
setx MAGENT_VISION_MMPROJ "E:\models\mmproj-model-f16.gguf"
```

Optional tuning on a **4 GB** GPU (coder already uses the card):

```powershell
setx MAGENT_VISION_LLAMA_ARGS "--jinja -c 4096 -ngl 10"
```

Open a **new** terminal, then run `magent`. You should see:

```
[mAgent] Starting llama-server with Qwen3-Coder-…
[mAgent] Coder model ready.
```

The vision model shows up in the activity log only for a message with an image: "Loading vision model …", then "Vision model unloaded".

Ways to send an image (Qwen Coder is text-only; VLM describes, coder acts on the summary):

- **F2** / **Ctrl+Shift+V** / `/attach` — Windows clipboard
- **`/attach C:\path\to\file.png`**
- **Paste in the task** — e.g. `"C:\Users\you\Desktop\shot.png" describe the image` (quotes required if the path has spaces)

| Your prompt | Activity | Behavior |
|-------------|----------|----------|
| **describe / read / explain** the image | Image Q&A | Text from vision summary only — **no** `project_tree`, `list_directory`, or shell |
| **fix / build / use as reference** + screenshot | Screenshot reference | Vision summary + **edit tools** on the project |

Routing uses **your** message only (not words inside the VLM summary), so “describe the image” does not scan an empty repo.

**`/serverlog vision`** — VLM server log. Env is re-read at startup (including Windows `setx` via registry).

Web smoke optional VLM QA uses the same vision server. Smoke fix nudges are **scoped** (only listed failures; no invented “transparent h1” fixes). Tune with **`/settings`** (`smoke_vision_on_edit`, `smoke_contrast`, …).

You can still point vision at **LM Studio** instead (no second llama): set `MAGENT_VISION_LM_HOST` and `MAGENT_VISION_MODEL_ID`, and **do not** set `MAGENT_VISION_LLAMA_MODEL`.

---

## Go back to LM Studio

Remove the two settings and open a new window:

```powershell
[Environment]::SetEnvironmentVariable("MAGENT_LLAMA_SERVER", $null, "User")
[Environment]::SetEnvironmentVariable("MAGENT_LLAMA_MODEL", $null, "User")
```

mAgent then uses LM Studio on `http://127.0.0.1:1234` again, like before.

---

## For advanced users

- If llama-server is **already running** on the same address, mAgent uses it for the session without starting a second copy.
- **Quit mAgent or mAgent Desktop** (`Ctrl+Shift+Q`, `/exit`, or close the Desktop app) stops llama on your configured **:8080** / **:8081** ports and frees RAM, unless you set `MAGENT_STOP_LLAMA_ON_QUIT=0` (leave models loaded for other tools).
- All settings:

| Setting | Default | Meaning |
|---------|---------|---------|
| `MAGENT_LLAMA_SERVER` | — | Path to `llama-server.exe` (required for this mode) |
| `MAGENT_LLAMA_MODEL` | — | Path to the `.gguf` model file (required for this mode) |
| `MAGENT_LLAMA_ARGS` | see above | Extra llama-server options (replaces the defaults) |
| `MAGENT_LLAMA_START_TIMEOUT_SEC` | `300` | How long to wait for the model to load |
| `MAGENT_LLAMA_CHECKPOINT_MIN_STEP` | `2048` | Passed as `--checkpoint-min-step` when your llama-server knows it and `MAGENT_LLAMA_ARGS` does not set it. Newer hybrid models (e.g. Qwen 35B-A3B) can reuse the prompt cache only from these checkpoints; llama.cpp's default 8192 makes early steps read the whole prompt again. `0` = leave llama.cpp's default |
| `MAGENT_POWER_PROFILE` | off | `1` / `high` — 50-step turns, 32k default `-c` when args unset |
| `MAGENT_MAX_AGENT_ITERATIONS` | `40` (`50` if power) | Tool steps allowed per turn |
| `MAGENT_PROMPT_BUDGET_TOKENS` | auto | Optional fixed chat token cap (overrides auto) |
| `MAGENT_LM_STUDIO_HOST` | `http://127.0.0.1:8080` in this mode | Address mAgent talks to |
| `MAGENT_VISION_LLAMA_MODEL` | — | VLM `.gguf` — loaded on 8081 only while an attached image is read |
| `MAGENT_VISION_MMPROJ` | auto `mmproj-model-f16.gguf` in model folder | Vision encoder for Qwen2.5-VL |
| `MAGENT_VISION_LLAMA_ARGS` | `--jinja -c 4096 -ngl 20` | Extra args for the VLM server |
| `MAGENT_VISION_LLAMA_HOST` | `http://127.0.0.1:8081` | Listen address for auto-started VLM |
| `MAGENT_VISION_MODEL_ID` | model file stem | OpenAI model id / `--alias` for vision calls |
| `MAGENT_VISION_LM_HOST` | `8081` when VLM llama auto-starts | Override only if vision runs elsewhere |
| `MAGENT_VISION_DESCRIBE_MAX_EDGE` | `1280` | Max screenshot edge sent to the VLM |
| `MAGENT_KIT_ROOT` | auto from `run.bat` | Folder containing `magent-kit.json` ([MAGENT_KIT.md](MAGENT_KIT.md)) |

- The model name shown in mAgent is the file name in lower case. It must contain `qwen` and `coder` so mAgent uses its Qwen Coder prompt profile — the Unsloth file names already do.
