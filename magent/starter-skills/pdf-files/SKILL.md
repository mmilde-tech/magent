---
name: pdf-files
description: Read, extract, merge, split, fill or create PDF files with Python (pypdf, reportlab).
triggers: pdf
version: 1.0.0
---

# pdf-files

Python in the workspace via `run_terminal` (shell permission). Project-local venv:
`python -m venv .venv` → `.venv\Scripts\python -m pip install pypdf` (+ `reportlab` to create PDFs).

## Tasks
- **Extract text:** `PdfReader(path).pages[i].extract_text()`. Empty text means a scanned image — say that
  OCR is needed (e.g. `ocrmypdf` / Tesseract if installed); do not invent content.
- **Merge:** `w = PdfWriter(); for f in files: w.append(f); w.write(out)`.
- **Split / pick pages:** `w.add_page(reader.pages[i])` for each wanted page (0-based in code, 1-based
  when you talk to the user).
- **Rotate:** `page.rotate(90)`. **Encrypt:** `w.encrypt(password)`.
- **Forms:** `reader.get_fields()` to list fields, `w.update_page_form_field_values(w.pages[0], {...})`.
- **Create:** reportlab `SimpleDocTemplate` + `Paragraph`/`Table`/`Spacer` (platypus) — it wraps text
  for you; use `canvas` only for exact positions. Or write HTML and convert with a tool that exists.
- Never overwrite the input; write `<name>.out.pdf` unless told otherwise.

## Check
Open the output with `PdfReader`, print page count and the first lines of text of page 1. Quote it.
