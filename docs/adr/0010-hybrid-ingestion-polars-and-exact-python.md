# ADR-0010: Hybrid ingestion: Polars for structure, exact Python for values

**Status:** Accepted (M2d)

## Context
Importing transactions needs speed on large files and exactness on money and time. Polars is fast and
parses CSV robustly, but its numeric and date inference is exactly what must not decide the value of
an amount or a timestamp. Pure Python (the `csv` module and `Decimal`) is exact and gives precise
per-row errors, but is slower for column-wide checks.

## Decision
- **Polars reads the file with every column as text** (`infer_schema=False`), so nothing is converted by the reader. It also performs the checks that are naturally column-wide: blank rows, missing values, currency format, source equals destination, repeated transaction ids.
- **Plain Python parses amounts and timestamps** (`app/ingestion/parsing.py`) using `Decimal` and `datetime.fromisoformat`, with strict ASCII-only patterns, exact quantisation and explicit rejection of anything that would lose information.
- **Each rule is implemented once**, in one place, so there is no second implementation that could disagree.
- **Per-row rejection, whole-file failure for structural damage.** A row that breaks a rule is rejected and the rest imported. A file that is not usable as a whole (more fields than the header, invalid UTF-8, mapped column missing, too many rows) fails the job. Rows with fewer fields are treated as missing values rather than guessed.
- **All-or-nothing database writes** per job (one transaction), with idempotent inserts (`ON CONFLICT DO NOTHING`) and graph reuse when an identical build already exists.
- **The pure domain module imports no framework** (enforced by import-linter); the worker composes it with the repositories.

## Alternatives
- Polars-only (typed decimals and datetimes): faster, but Polars' decimal support is less mature and its parsing choices would become silent rules.
- `csv` + `Decimal` only: simplest, but slower for column-wide checks and more code for them.
- Database-side validation (staging table + SQL): powerful but moves rules into SQL where they are harder to test exhaustively and to reuse for later research code.

## Consequences
+ Exact amounts and times, rule behaviour covered by unit and property-based tests, speed from Polars where it is safe.
+ Measured: 1,000,000 rows read and validated in about 13 s, peak memory about 870 MB.
- Two libraries' behaviour to understand (for example Polars returns blank lines as all-empty rows and fills missing trailing fields with empty values; both are handled and tested explicitly).
- Memory grows with file size (whole file held as strings). Streaming validation is a possible later step if files grow beyond the upload limit.
