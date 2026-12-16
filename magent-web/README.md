# mAgent promo site

Static promo page for [mAgent](https://github.com/mmilde-tech/magent) — local coding agent (llama-server + optional VLM, trust gates, EDIT/EXPLORE harness).

**Pages:** `index.html` (marketing) · `docs.html` (short protocol) · repo `SETUP_GUIDE.html` (full install + embedded markdown docs).

Open `index.html` in a browser, or:

```powershell
cd E:\work\magent-web
python -m http.server 4173
```

Then visit `http://127.0.0.1:4173`.

## Sync with the agent repo

Copy or mirror changes into `magent/magent-web/` when publishing from the main repo. After editing `docs/*.md` in the agent tree, regenerate the offline guide:

```powershell
cd E:\work\magent
.\.venv\Scripts\python.exe scripts\embed_setup_guide_docs.py
```

Covered briefly in `docs.html`, in full in the repo: `docs/MCP.md`. Not covered on this short site: `docs/EDIT_EVAL_LIVE.md`, `docs/NEXT_IMPROVEMENT_PLAN.md`, `docs/EVALS.md`.