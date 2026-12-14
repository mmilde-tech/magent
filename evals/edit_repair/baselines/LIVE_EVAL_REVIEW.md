# mAgent live edit-repair eval

- **Updated:** 2026-12-14 01:29 UTC
- **Status:** complete
- **Model:** `unknown`
- **Runs per fixture:** 3
- **LLM reachable (at write):** True

## Summary

- Live runs recorded: **36**
- Fix rate: **0.75**
- Regression rate: **0.0**
- Mean iterations: **17.56**
- Mean elapsed (sec): **280.16**
- Total edit tool errors: **7**
- Total reverted edits: **0**

## Per-run rows

| Fixture | Fixed | Regress | Iters | Tools | Edit err | Reverted | sec |
|---------|-------|---------|-------|-------|----------|----------|-----|
| node_missing_await | True | False | 17 | 17 | 0 | 0 | 0.0 |
| node_missing_await | True | False | 14 | 14 | 0 | 0 | 0.0 |
| node_missing_await | True | False | 25 | 23 | 0 | 0 | 0.0 |
| node_util_breaks_caller | True | False | 18 | 16 | 0 | 0 | 0.0 |
| node_util_breaks_caller | True | False | 25 | 23 | 0 | 0 | 0.0 |
| node_util_breaks_caller | True | False | 19 | 18 | 0 | 0 | 0.0 |
| node_wrong_this_binding | True | False | 25 | 23 | 0 | 0 | 0.0 |
| node_wrong_this_binding | True | False | 23 | 21 | 0 | 0 | 0.0 |
| node_wrong_this_binding | True | False | 16 | 14 | 0 | 0 | 0.0 |
| python_keyerror_empty_cart | True | False | 17 | 16 | 0 | 0 | 0.0 |
| python_keyerror_empty_cart | False | False | 1 | 0 | 0 | 0 | 107.87 |
| python_keyerror_empty_cart | True | False | 14 | 12 | 0 | 0 | 402.27 |
| python_mutable_default_arg | True | False | 15 | 13 | 0 | 0 | 191.65 |
| python_mutable_default_arg | True | False | 12 | 10 | 0 | 0 | 155.65 |
| python_mutable_default_arg | True | False | 12 | 11 | 0 | 0 | 171.91 |
| python_off_by_one_loop | True | False | 13 | 12 | 0 | 0 | 160.15 |
| python_off_by_one_loop | True | False | 17 | 15 | 0 | 0 | 264.71 |
| python_off_by_one_loop | True | False | 10 | 10 | 0 | 0 | 180.26 |
| python_rename_missed_caller | True | False | 17 | 15 | 2 | 0 | 181.96 |
| python_rename_missed_caller | True | False | 26 | 25 | 1 | 0 | 370.4 |
| python_rename_missed_caller | True | False | 20 | 18 | 2 | 0 | 219.86 |
| ts_interface_field_rename | True | False | 17 | 15 | 0 | 0 | 200.89 |
| ts_interface_field_rename | True | False | 16 | 14 | 0 | 0 | 199.19 |
| ts_interface_field_rename | True | False | 15 | 13 | 0 | 0 | 168.2 |
| ts_missing_null_check | False | False | 18 | 17 | 0 | 0 | 318.67 |
| ts_missing_null_check | False | False | 16 | 14 | 0 | 0 | 216.86 |
| ts_missing_null_check | False | False | 18 | 17 | 0 | 0 | 286.12 |
| web_event_delegation | False | False | 35 | 33 | 1 | 0 | 1067.37 |
| web_event_delegation | False | False | 22 | 21 | 1 | 0 | 317.37 |
| web_event_delegation | True | False | 15 | 13 | 0 | 0 | 307.63 |
| web_form_submit_reload | True | False | 14 | 13 | 0 | 0 | 228.22 |
| web_form_submit_reload | True | False | 21 | 20 | 0 | 0 | 414.77 |
| web_form_submit_reload | True | False | 20 | 18 | 0 | 0 | 350.2 |
| web_shared_css_class | False | False | 15 | 15 | 0 | 0 | 270.29 |
| web_shared_css_class | False | False | 17 | 16 | 0 | 0 | 275.09 |
| web_shared_css_class | False | False | 17 | 17 | 0 | 0 | 256.52 |

## Artifacts

- `live_scores.json` — machine-readable scores + model metadata
- `latest.json` — baseline bundle when `--write-baseline` is set
- `live_run_checkpoint.json` — resume checkpoint while a long run is active

_Fixed 27/36 non-skipped runs in this snapshot._
