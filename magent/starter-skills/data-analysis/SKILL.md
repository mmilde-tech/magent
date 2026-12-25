---
name: data-analysis
description: Analyse CSV/JSON/Excel data with Python — clean, summarise, group, chart — and report numbers taken from real output.
triggers: analyse, analyze, analysis, statistics, median, chart$, charts$, plot$, plots$, dataset, data set, csv, pandas, matplotlib, visualize, visualise
version: 1.0.0
---

# data-analysis

## Setup
Project-local venv (`python -m venv .venv`) and install only what is needed: `pandas` (+ `openpyxl` for
xlsx, `matplotlib` for charts). For a small CSV the standard `csv` + `statistics` modules are enough.

## Method
1. **Look before computing:** print shape, column names, dtypes, 5 sample rows, missing values per column.
   Say what each column seems to mean; ask only if the question cannot be answered without it.
2. Clean explicitly and report it: parse dates (`pd.to_datetime`), numbers with `,` decimals
   (`decimal=","`), drop or fill missing values — say how many rows that touched.
3. Answer the question with code in `scripts/analysis_<topic>.py` so it can be re-run.
4. Charts: matplotlib, one idea per chart, labelled axes with units, title, `plt.tight_layout()`,
   `savefig("out/<name>.png", dpi=150)`. Never `plt.show()` (no screen in the agent's shell).

## Reporting rules
- Every number in your answer comes from output you ran in this turn — quote it. No estimates presented as
  results.
- Give the row count the result is based on, and mention outliers or gaps that change the conclusion.
- Correlation is not cause; say so when the user asks "why".
