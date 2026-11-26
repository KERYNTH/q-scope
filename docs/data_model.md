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
| source_file_sha256 | char(64) | NULL until upload | provenance, duplicate-upload detection |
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

### transactions (graph edges)
| Column | Type | Constraints | Rationale |
|---|---|---|---|
| transaction_id | uuid | PK | internal |
| dataset_id | uuid | FK, NOT NULL | |
| source_transaction_id | text | NOT NULL | original id from file |
| source_account_id | uuid | FK accounts, NOT NULL | u_i |
| destination_account_id | uuid | FK accounts, NOT NULL | v_i |
| amount | numeric(20,4) | NOT NULL, CHECK amount >= 0 | a_i, exact |
| currency | char(3) | NOT NULL | c_i, ISO 4217 format check; no conversion in v0.1 |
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
| accepted_transaction_count, rejected_row_count | integer | NULL until finished |
| Partial UNIQUE | | one non-terminal job per dataset |

### import_validation_errors
`error_id`, `job_id` FK, `row_number` int, `field_name` text, `error_code` text, `message` text, `offending_value` text (truncated to 200 chars).

### graphs
| Column | Type | Constraints |
|---|---|---|
| graph_id | uuid | PK |
| dataset_id | uuid | FK, NOT NULL |
| version_number | integer | UNIQUE (dataset_id, version_number) |
| construction_config | jsonb | NOT NULL — e.g. `{"edge_model":"event","currency_policy":"store_only","self_transfer_policy":"reject"}` |
| node_count, edge_count | integer | NOT NULL, recorded at build |
| built_by_job_id | uuid | FK processing_jobs |

### audit_logs (append-only)
`audit_log_id`, `actor_user_id` (nullable for failed logins), `action` (e.g. `user.login`, `dataset.upload`), `resource_type`, `resource_id`, `outcome` (success/denied/failure), `ip_address`, `details` jsonb (no secrets). Application DB role has INSERT + SELECT only; a trigger rejects UPDATE/DELETE.

## Invariants (tested in M2/M3)
For dataset D with accepted rows R:
- |V| = |{distinct external_account_id in R}| and |E| = |R|.
- Σ_v in_degree(v) = Σ_v out_degree(v) = |E|.
- For every edge: (source, destination, amount, occurred_at, source_transaction_id) equals the source row.
- Re-processing the same file produces identical sets (idempotency).
- `occurred_at` stored in UTC; `amount` never passes through floating point.

## Deferred tables
`candidates`, `candidate_members(candidate_id, transaction_id)` (references, never copies), `experiments` — after M3.
