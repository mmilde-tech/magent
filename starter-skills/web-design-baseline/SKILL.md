---
name: web-design-baseline
description: Clean, consistent CSS for NEW web pages and apps — design tokens, reset, layout helpers (plain CSS, no framework).
triggers: new page, new website, new site, landing page, create a page, create a website, create a web, build a website, build a web, make a website, portfolio site
version: 1.0.0
---

# web-design-baseline

Use when **creating** a page, site or web app. Not for small fixes in an existing
stylesheet — there, follow the file's own style (see **extend-existing-app**).
If the project already uses Tailwind, Bootstrap or another framework, follow it instead.

## Files

- `index.html` links `css/style.css` (and `js/app.js` if needed). No inline `style=""`.
- Order inside `style.css`: 1) tokens 2) reset 3) layout helpers 4) components 5) media queries per component.
- One comment header per section (`/* —— Card —— */`). Each selector is written **once**.

## 1. Tokens first — then only use tokens

Pick values that fit the request (brand, mood, dark/light); keep the names.

```css
:root {
  --bg: #0f1115;  --surface: #171a21;  --text: #e8eaf0;  --muted: #9aa3b2;
  --accent: #4f7cff;  --accent-text: #ffffff;  --border: #2a2f3a;
  --font: system-ui, -apple-system, "Segoe UI", sans-serif;
  --step--1: 0.875rem; --step-0: 1rem; --step-1: 1.25rem; --step-2: 1.75rem; --step-3: clamp(2rem, 5vw, 3rem);
  --space-1: 0.25rem; --space-2: 0.5rem; --space-3: 1rem; --space-4: 1.5rem; --space-5: 2.5rem; --space-6: 4rem;
  --radius: 10px;  --shadow: 0 8px 24px rgb(0 0 0 / 0.25);  --max: 72rem;
}
```

- Colors, font sizes, spacing, radius and shadows come from `var(--…)` — no magic numbers in components.
- Text vs background must be readable (aim for WCAG AA: 4.5:1 body text).

## 2. Reset (short)

```css
*, *::before, *::after { box-sizing: border-box; }
body { margin: 0; font-family: var(--font); font-size: var(--step-0); line-height: 1.6; color: var(--text); background: var(--bg); }
img, svg, video { display: block; max-width: 100%; }
button, input, select, textarea { font: inherit; color: inherit; }
```

## 3. Layout helpers (use instead of one-off margins)

```css
.container { width: min(100% - 2 * var(--space-3), var(--max)); margin-inline: auto; }
.stack > * + * { margin-top: var(--space-3); }
.cluster { display: flex; flex-wrap: wrap; gap: var(--space-3); align-items: center; }
.grid { display: grid; gap: var(--space-4); grid-template-columns: repeat(auto-fit, minmax(16rem, 1fr)); }
```

## 4. Components

- Class names describe the thing: `.card`, `.card__title`, `.btn`, `.btn--primary`. Avoid styling by tag deep inside (`.page div ul li a`).
- Every interactive element has `:hover` and a visible `:focus-visible` outline.
- Use `gap` in flex/grid instead of margins between siblings.
- Transitions short (150–250ms) and wrapped by `@media (prefers-reduced-motion: reduce)` when large.

## 5. Responsive

- Mobile first: base styles for small screens, then `@media (min-width: 48rem)` for wider.
- Put each component's media query right after that component.
- No fixed widths on containers; use `max-width`, `min()`, `clamp()`.

## Done

Before finishing: no duplicate selectors, every color/size uses a token, links to css/js
files exist on disk. Then load **verify-work**.
