---
name: web-research
description: Research a question on the web with sources — search, read the pages, compare, cite.
triggers: search the web, search online, look up, look it up, research, find online, latest version, current price, news about, compare products, sources for
version: 1.0.0
---

# web-research

## Tools
- `web_search` and `web_fetch` exist only in **Ask mode** with web search switched on (`/ask`, and
  `/settings` → `web_search_ask`, or `MAGENT_WEB_SEARCH_ASK=1`). If they are not in your tool list, say so
  in one sentence and tell the user how to turn them on. Do not answer current facts from memory as if you
  had searched.
- In Act mode with shell, a package's own CLI can answer version questions without the web
  (`npm view <pkg> version`, `python -m pip index versions <pkg>`).

## Method
1. Turn the question into 2–4 focused searches (product/library name + exact topic + year when it matters).
2. Open the best results with `web_fetch` — prefer official docs, release notes, the vendor's site, standards
   bodies; use forums and blogs as secondary.
3. Cross-check any number, date or version in at least two sources, or say it comes from one.
4. Stop when the question is answered; do not keep searching for completeness.

## Answer
- Lead with the answer, then the evidence. Mark what is uncertain or disputed.
- Cite every claim from the web with its source link (title + URL). Give the date of the source when the
  topic changes fast.
- Quote at most a short sentence from a page; summarise the rest in your own words.
