# Open questions

| ID | Question | Needed by | Default until resolved |
|---|---|---|---|
| U1 | Is diversity defined by evidence overlap (shared transactions/accounts) or structural similarity? | Topic 3 | Not implemented |
| U2 | Strict vs non-strict ordering for time-respecting paths; tie handling for coarse timestamps | M3 | `strict`, explicit request parameter |
| U3 | Multi-currency handling | M2 | Store currency; no conversion; amounts compared only within a currency |
| U4 | IBM AMLSim: exact version, licence, label semantics, column mapping | M2 | Hand-built synthetic fixture until verified |
| U5 | Sharing model (workspaces/ACLs) | M2 | Single shared workspace; writes owner/admin only |
| U6 | Self-transfers (source = destination) | M2 | Rejected with `SELF_TRANSFER` validation error and reported |
| U7 | Refresh tokens / session revocation | hardening | 15-minute access tokens, re-login |
