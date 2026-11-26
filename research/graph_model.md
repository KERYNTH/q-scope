# Graph model (Topic 1) and its code identifiers

Status: draft. Definitions are the project's working formalisation, not new results.

## Definition
A **transaction multigraph** is G = (V, E, src, dst) with finite vertex set V (accounts), finite edge set E (transactions), and maps src, dst : E → V. Parallel edges (same src, dst) and, in general, self-loops are allowed by the model; v0.1 rejects self-loops at ingestion (open question U6).

Edge attributes: amount a : E → ℚ≥0, currency c : E → ISO-4217 codes, timestamp t : E → UTC instants, identity id : E → source transaction ids (injective within a dataset).

Degree: out(v) = |{e : src(e)=v}|, in(v) = |{e : dst(e)=v}|.
Handshake identity for directed multigraphs: Σ_v in(v) = Σ_v out(v) = |E|. (Each edge contributes exactly one to one in-degree and one out-degree.)

Weakly connected components: components of the underlying undirected multigraph. Strongly connected components: maximal sets where every vertex reaches every other along directed edges.

## Glossary: math ↔ code
| Math | Meaning | Code identifier |
|---|---|---|
| V | accounts | `accounts`, node ids = `external_account_id` |
| E | transactions | `transactions`, edge key = `source_transaction_id` |
| src(e), dst(e) | endpoints | `source_account`, `destination_account` |
| a(e) | amount | `amount` (Decimal) |
| c(e) | currency | `currency` |
| t(e) | timestamp | `occurred_at` |
| in(v), out(v) | degrees | `in_degree`, `out_degree` |
