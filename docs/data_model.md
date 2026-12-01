# Data model (v0.1, M2 schema)

Status: draft for approval. Types are PostgreSQL types. All primary keys are UUIDs. All tables have `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.

```mermaid
erDiagram
    users ||--o{ datasets : owns
    datasets ||--o{ accounts : contains
    datasets ||--o{ transactions : contains
    accounts ||--o{ transactions : "source / destination"
    datasets ||--o{ processing_jobs : "processed by"
    processing_jobs ||--o{ import_validation_errors : reports
    datasets ||--o{ graphs : "built into"
    users ||--o{ audit_logs : performs
```

## Tables

### users
| Column | Type | Constraints | Rationale |
|---|---|---|---|
| user_id | uuid | PK | |
| email | citext | NOT NULL, UNIQUE `uq_users_email` | login identity, case-insensitive |
| password_hash | text | NOT NULL | argon2id |
| role | text | NOT NULL, CHECK in (admin, researcher, viewer) | RBAC |
| is_active | boolean | NOT NULL default true | disable without deleting (audit integrity) |

### datasets
| Column | Type | Constraints | Rationale |
|---|---|---|---|
| dataset_id | uuid | PK | |
| owner_user_id | uuid | FK users, NOT NULL | ownership checks |
| name | text | NOT NULL | |
| version_number | integer | NOT NULL, ≥1 | new upload = new version of same `name` per owner; UNIQUE (owner_user_id, name, version_number) |
| status | text | NOT NULL, CHECK in (created, uploaded, processing, ready, failed) | lifecycle |
| source_file_sha256 | text | NULL until upload; CHECK 64 lowercase hex characters | provenance, duplicate-upload detection |
| source_file_storage_key | text | NULL until upload | generated name, never user-supplied |
| original_file_name | text | NULL | display only, never used as a path |
| column_mapping | jsonb | NULL | user mapping of file columns to canonical fields |

### accounts (graph vertices)
| Column | Type | Constraints |
|---|---|---|
| account_id | uuid | PK |
| dataset_id | uuid | FK datasets ON DELETE CASCADE, NOT NULL |
| external_account_id | text | NOT NULL, original identifier unchanged |
| UNIQUE | | `uq_accounts_dataset_id_external_account_id` |
| UNIQUE | | `uq_accounts_dataset_id_account_id` — target of the composite foreign keys in `transactions` (a transaction can only reference accounts of its own dataset) |

### transactions (graph edges)
| Column | Type | Constraints | Rationale |
|---|---|---|---|
| transaction_id | uuid | PK | internal |
| dataset_id | uuid | FK, NOT NULL | |
| source_transaction_id | text | NOT NULL | original id from file |
| source_account_id | uuid | NOT NULL; composite FK `(dataset_id, source_account_id)` → `accounts(dataset_id, account_id)` | u_i, same dataset enforced by the database |
| destination_account_id | uuid | NOT NULL; composite FK `(dataset_id, destination_account_id)` → `accounts(dataset_id, account_id)` | v_i, same dataset enforced by the database |
| amount | numeric(20,4) | NOT NULL, CHECK amount >= 0 | a_i, exact; up to 16 integer digits and 4 decimals. PostgreSQL silently *rounds* extra decimals on insert, so ingestion must reject them (M2d) |
| currency | text | NOT NULL, CHECK `^[A-Z]{3}$` | c_i, three-letter format only (membership in ISO 4217 not checked); no conversion in v0.1 |
| occurred_at | timestamptz | NOT NULL | t_i, UTC |
| original_timestamp_text | text | NOT NULL | provenance of normalisation |
| transaction_type | text | NULL | |
| extra_attributes | jsonb | NULL | unmapped columns, preserved |
| UNIQUE | | `uq_transactions_dataset_id_source_transaction_id` | idempotent import |
| INDEX | | `ix_transactions_dataset_id_occurred_at` | window queries |
| INDEX | | `ix_transactions_dataset_id_source_account_id`, `..._destination_account_id` | neighbourhood queries |

### processing_jobs
| Column | Type | Constraints |
|---|---|---|
| job_id | uuid | PK |
| dataset_id | uuid | FK, NOT NULL |
| requested_by_user_id | uuid | FK users, NOT NULL |
| job_type | text | CHECK in (import_and_build_graph) |
| status | text | CHECK in (queued, running, succeeded, failed) |
| started_at, finished_at | timestamptz | NULL |
| failure_message | text | NULL |
| total_row_count, accepted_transaction_count, rejected_row_count | integer | NULL until finished, CHECK >= 0. Data rows read (blank lines excluded); accepted + rejected = total |
| validation_errors_truncated | boolean | NOT NULL default false; true when more issues were found than are stored |
| processing_options | jsonb | NOT NULL default `{}`; the options requested for this run, read by the worker |
| resulting_graph_id | uuid | FK graphs ON DELETE SET NULL; the graph built, or reused when an identical one existed |
| INDEX | | `ix_processing_jobs_status_created_at` supports the worker's claim query |
| Partial UNIQUE | | one non-terminal job per dataset |

### import_validation_errors
`error_id`, `job_id` FK, `sequence_number` int (position in the job's issue list: rows ascending, then field order; gives a stable page order), `row_number` int (1-based data row after the header; blank lines still count), `field_name` text, `error_code` text, `message` text, `offending_value` text (truncated to 200 chars). Index `(job_id, sequence_number)`. At most 10,000 issues are stored per job (`validation_errors_truncated` says when more were found).

### graphs
| Column | Type | Constraints |
|---|---|---|
| graph_id | uuid | PK |
| dataset_id | uuid | FK, NOT NULL |
| version_number | integer | UNIQUE (dataset_id, version_number) |
| construction_config | jsonb | NOT NULL — e.g. `{"edge_model":"event","currency_policy":"store_only","self_transfer_policy":"reject"}` |
| node_count, edge_count | integer | NOT NULL, ≥ 0, recorded at build |
| built_by_job_id | uuid | FK processing_jobs, nullable, ON DELETE SET NULL (the graph record outlives job housekeeping) |

### audit_logs (append-only)
`audit_log_id`, `actor_user_id` (nullable for failed logins), `action` (e.g. `user.login`, `dataset.upload`), `resource_type`, `resource_id`, `outcome` (success/denied/failure), `ip_address` (inet), `details` jsonb (no secrets). Indexes on `(actor_user_id, created_at)` and `(action, outcome, created_at)`.

**Append-only enforcement (implemented in M2a, ADR-0008):** triggers `audit_logs_block_update_delete` and `audit_logs_block_truncate` reject UPDATE, DELETE and TRUNCATE for every database user, including the table owner, with SQLSTATE 23001. A privileged user could still drop the trigger. Separate least-privilege database roles (migration user vs application user with INSERT/SELECT only) are a tracked follow-up (open question U9, `docs/roadmap.md`).

## Delete behaviour
Deleting a `datasets` row removes its `accounts`, `transactions`, `processing_jobs` (and their `import_validation_errors`) and `graphs` through `ON DELETE CASCADE`. `users` are never deleted (deactivate with `is_active`), so audit history keeps its actor.

## Invariants (tested in M2/M3)
For dataset D with accepted rows R:
- |V| = |{distinct external_account_id in R}| and |E| = |R|.
- Σ_v in_degree(v) = Σ_v out_degree(v) = |E|.
- For every edge: (source, destination, amount, occurred_at, source_transaction_id) equals the source row.
- Re-processing the same file produces identical sets (idempotency).
- `occurred_at` stored in UTC; `amount` never passes through floating point.

## Deferred tables
`candidates`, `candidate_members(candidate_id, transaction_id)` (references, never copies), `experiments` — after M3.

## Import rules (M2d, `app/ingestion/`)
A row is accepted only if it breaks none of these rules; otherwise it is rejected with one issue per
broken rule and the rest of the file is still imported. `INGESTION_RULES_VERSION` (currently 1) is
stored in every graph's `construction_config`.

| Rule | Error code | Detail |
|---|---|---|
| Required value present | `MISSING_VALUE` | transaction_id, source_account, destination_account, amount, currency and timestamp must not be empty or only spaces. A row with fewer fields than the header gets empty values for the rest. |
| Amount is an exact plain decimal | `INVALID_DECIMAL` | ASCII digits with an optional `.` and optional leading `+`. No thousands separators, exponent (`1e3`), `NaN`, currency symbol or non-ASCII digits. At most 4 decimal places (trailing zeros are fine) and 16 integer digits. Extra precision is rejected, never rounded. |
| Amount is not negative | `NEGATIVE_AMOUNT` | `-0` is read as 0. |
| Timestamp is ISO-8601 | `INVALID_TIMESTAMP` | With an offset or `Z` it is converted to UTC. Without one (including a plain date) it is read as UTC (`naive_timestamp_policy=assume_utc`, U8). Day/month formats, epoch seconds and years outside 1900-2200 are rejected. The original text is kept. |
| Currency is three letters | `INVALID_CURRENCY` | Stored upper-case. No conversion between currencies (U3). |
| Source differs from destination | `SELF_TRANSFER` | Reported on `destination_account` (U6). Account ids are compared exactly: `A`, `a` and `A ` are three accounts. |
| Transaction id is unique | `DUPLICATE_TRANSACTION_ID` | The first row that passes every other rule keeps the id; later valid rows with the same id are rejected. A row rejected for another reason does not use up its id. |

Whole-file failures (the job fails and nothing is imported): a row with more fields than the header,
text that is not valid UTF-8, a mapped column missing from the file, more rows than the limit, no
data rows, or every row rejected (the reasons are kept). Completely empty lines are ignored.
Columns that are not mapped are kept per transaction in `extra_attributes`.
