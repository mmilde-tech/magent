---
name: word-document
description: Create or edit Word documents (.docx) with python-docx — headings, styles, tables, images, page setup.
triggers: word document, word file, docx, .doc file, letter template, ms word, microsoft word
version: 1.0.0
---

# word-document

Use a Python script in the workspace, run with `run_terminal` (needs shell permission).

## Setup (project-local)
`python -m venv .venv` → `.venv\Scripts\python -m pip install python-docx` (Linux/macOS: `.venv/bin/python`).
Script in `scripts/make_<name>.py`; output next to it or where the user said.

## Rules
- Use built-in styles so Word's navigation and table of contents work: `doc.add_heading(text, level=1)`,
  `doc.add_paragraph(text, style="List Bullet")`, `"List Number"`, `"Quote"`. No fake headings made of bold
  text.
- Tables: `doc.add_table(rows=1, cols=n, style="Table Grid")`, header row bold, add rows in a loop.
- Images: `doc.add_picture(path, width=Inches(6))`. Page breaks: `doc.add_page_break()`.
- Page setup: `section = doc.sections[0]`; margins `section.left_margin = Cm(2.5)`; landscape needs both
  `orientation` and swapped `page_width`/`page_height`.
- Editing an existing file: change text **inside runs** so formatting stays (`for p in doc.paragraphs:
  for r in p.runs`). Replacing `p.text` wipes the formatting of that paragraph. Text split across runs will
  not match a simple search — join runs to find it, then edit the first run and clear the others.
- Save to a new name first (`<name>.out.docx`) unless the user asked to change the file in place.
- Old `.doc` files cannot be read by python-docx — say so; LibreOffice can convert
  (`soffice --headless --convert-to docx file.doc`) if it is installed.
- A PDF version: `soffice --headless --convert-to pdf file.docx` when LibreOffice exists; otherwise say
  it is not available.

## Check
Re-open the result with `Document(path)` and print the headings and paragraph count (and table sizes).
Quote it and give the output path.
