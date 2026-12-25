---
name: excel-spreadsheet
description: Create, read or change Excel workbooks (.xlsx) and CSV files with Python (openpyxl) — formulas, formatting, charts.
triggers: excel$, xlsx, xlsm, spreadsheet, workbook, worksheet, pivot, csv file
version: 1.0.0
---

# excel-spreadsheet

Use a Python script in the workspace, run with `run_terminal` (needs shell permission).

## Setup (once per project — project-local, never a global install)
- `python -m venv .venv` then `.venv\Scripts\python -m pip install openpyxl` (Windows) or
  `.venv/bin/python -m pip install openpyxl` (Linux/macOS). Add `pandas` only for heavy data work.
- Put the code in `scripts/make_<name>.py` so the user can run it again. Run it with the venv's python.

## Rules
- **Never overwrite the user's file in place** on the first try: write `<name>.out.xlsx` (or ask), unless
  the user asked to edit the file itself. openpyxl drops pivot tables, macros and some charts when it saves —
  warn before saving over such a workbook. `.xlsm`: `load_workbook(path, keep_vba=True)`.
- Keep numbers as numbers (not strings) and dates as `datetime`. Set `cell.number_format`
  (`"#,##0.00"`, `"0%"`, `"yyyy-mm-dd"`).
- Prefer real formulas where the user will edit inputs: `ws["D2"] = "=B2*C2"`. openpyxl does **not**
  calculate formulas; values appear when Excel opens the file. If you must report results, compute them in
  Python too and say which ones are formulas.
- Reading values of formula cells: `load_workbook(path, data_only=True)` returns the last values Excel
  saved (None if the file was never opened in Excel).
- Header row: bold, fill, `ws.freeze_panes = "A2"`, `ws.auto_filter.ref = ws.dimensions`; set column
  widths from the longest value. Tables: `openpyxl.worksheet.table.Table`.
- Charts: `openpyxl.chart` (`BarChart`, `LineChart`, `Reference`) placed next to the data.
- CSV: `csv` module with `newline=""` and `encoding="utf-8-sig"` so Excel opens umlauts correctly.

## Check
Re-open the saved file in the same script (or a second run) and print sheet names, dimensions and the
first rows. Quote that output. Report the path of the file you wrote.
