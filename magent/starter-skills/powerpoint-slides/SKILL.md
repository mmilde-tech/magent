---
name: powerpoint-slides
description: Create or edit PowerPoint decks (.pptx) with python-pptx — layouts, bullet text, images, charts, speaker notes.
triggers: powerpoint, pptx, slide deck, slides$, presentation deck
version: 1.0.0
---

# powerpoint-slides

Python in the workspace via `run_terminal`. Project-local venv:
`python -m venv .venv` → `.venv\Scripts\python -m pip install python-pptx`.

## Build
- Start from the user's template when given (`Presentation("template.pptx")`) so fonts and colors match;
  else `Presentation()` and set `prs.slide_width = Inches(13.333)`, `slide_height = Inches(7.5)` (16:9).
- Use layouts and placeholders, not loose text boxes: layout 0 = title, 1 = title + content, 5 = title only,
  6 = blank. `slide.shapes.title.text = ...`; bullets go into `placeholders[1].text_frame`
  (`p = tf.add_paragraph(); p.text = ...; p.level = 1`).
- One message per slide, at most ~6 bullets of a few words. Put detail in speaker notes:
  `slide.notes_slide.notes_text_frame.text = ...`.
- Images: `slide.shapes.add_picture(path, left, top, width=...)` (give only width to keep the ratio).
- Charts: `CategoryChartData` + `slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, ...)`.
- Save as a new file unless the user asked to change theirs.

## Check
Re-open the file, print each slide's number, title and bullet count. Quote it and give the path.
