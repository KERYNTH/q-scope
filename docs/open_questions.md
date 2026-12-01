# Open questions

| ID | Question | Needed by | Default until resolved |
|---|---|---|---|
| U1 | Is diversity defined by evidence overlap (shared transactions/accounts) or structural similarity? | Topic 3 | Not implemented |
| U2 | Strict vs non-strict ordering for time-respecting paths; tie handling for coarse timestamps | M3 | `strict`, explicit request parameter. Decided in M3: `ordering` (`strict`/`non_strict`) and `path_kind` (`simple`/`walk`) are request parameters; `temporal_mode=static` ignores time. |
| U3 | Multi-currency handling | M2 | Store currency; no conversion; amounts compared only within a currency |
| U4 | IBM AMLSim: exact version, licence, label semantics, column mapping | M2 | Hand-built synthetic fixture until verified |
| U5 | Sharing model (workspaces/ACLs) | M2 | Single shared workspace: everyone authenticated can read all datasets; creating needs admin/researcher; upload/delete needs owner or admin (403 otherwise, audited). Implemented in M2c. |
| U6 | Self-transfers (source = destination) | M2 | Rejected with `SELF_TRANSFER` and reported. Implemented in M2d; revisit if a dataset needs them. |
| U7 | Refresh tokens / session revocation | hardening | 15-minute access tokens, re-login |
| U8 | Timestamps without a timezone (e.g. `2020-03-01`, `2020-03-01 10:00:00`) | M2d | Interpreted as UTC; original text kept in `original_timestamp_text`; policy `naive_timestamp_policy=assume_utc` recorded in the graph's `construction_config`. Revisit if a dataset's real timezone is known. |
| U9 | Separate least-privilege database roles (migration/owner vs application) so the audit-log triggers cannot be dropped by the application | M6 hardening | Triggers only (ADR-0008) |
| U10 | Argon2id parameters: library defaults are used; confirm against the current OWASP Password Storage Cheat Sheet and RFC 9106 before any real deployment | M2b / hardening | `argon2-cffi` defaults |
| U11 | Should a file whose rows are ALL rejected leave the dataset `failed` (current), or `ready` with zero transactions? | M2d | `failed`, with the reasons kept on the job |
| U12 | Should extra file columns be kept per transaction (current, in `extra_attributes`) or only for a chosen allow-list? Labels such as `is_fraud` would be stored this way | M3 | All unmapped columns are kept |
