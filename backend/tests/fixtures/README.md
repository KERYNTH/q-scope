# Test fixtures

Small, hand-written, synthetic CSV files. No real data.

| File | Purpose |
|---|---|
| `transactions_small_valid.csv` | 40 valid rows over 8 accounts: parallel edges (A to B four times), cycles, two currencies, a quoted field with a comma and with doubled quotes, non-ASCII text, an empty `memo`, and every supported timestamp form (`Z`, `+05:30`, `-08:00`, `+14:00`, `-12:00`, space separator, date only, fractional seconds, basic format). Extra columns `memo` and `is_fraud` must end up in `extra_attributes`. |
| `transactions_with_errors.csv` | One row per rejection rule plus a blank line and three valid rows. The exact expected issues are listed in `tests/integration/test_import_jobs.py`. |
| `transactions_column_aliases.csv` | Different column names; needs a `column_mapping` on upload. `kind` maps to `transaction_type`; `branch` is an extra column. |
| `transactions_temporal_cases.csv` | Eight rows built so the temporal answers are known by reasoning: A to B on day 5 but B to C on day 3 (C is reachable statically, not in time); B to D and D to E at the same instant (E is reachable only in non-strict mode); and a cycle F to G, G to F, F to G, G to H (a walk may loop, a simple path may not). Used by `tests/integration/test_temporal_api.py`. |

AMLSim: its default output file names and columns are not verified yet (its licence and label meanings
still need checking), so no AMLSim data is committed. The `column_mapping` feature is how its files will be adapted.
