# ADR-0011: Graph questions are answered by SQL where bounded, and by bounded in-memory algorithms otherwise

**Status:** Accepted (M3)

## Context
A graph is a recipe over a dataset's stored transactions (ADR-0003). Questions about it differ in
cost: pages of edges, account degrees and activity histograms are aggregations a database does
well; components, reachability and paths need the edges as a graph. The browser must never receive
the whole dataset, and a request must never silently answer from a partial graph.

## Decision
- **SQL answers what SQL does well:** lists, edge pages, account degrees and activity buckets run in
  PostgreSQL through `GraphQueryRepository`, using the existing indexes. Buckets are cut in UTC
  (`date_trunc` on the UTC wall clock, Monday weeks) and money is summed per currency, exactly.
- **Algorithms run in memory on the pure `graph` module:** summary components, neighbourhoods,
  reachability and paths load only the edges inside the requested window into plain dataclasses.
- **A hard limit protects the server:** if the window holds more than
  `QSCOPE_MAX_EDGES_LOADED_FOR_ANALYSIS` transactions (default 200,000) the answer is
  `422 QUERY_LIMIT_EXCEEDED` telling the caller to narrow the window. The server never answers from
  a partial graph. Histograms are refused above 5,000 non-empty buckets in the same way.
- **Searches are bounded and say so:** path search stops at the requested number of paths or at a
  step budget and reports `is_truncated`; results come in a fixed, documented order.
- **Two implementations of bucketing exist on purpose** (SQL for scale, Python as the reference).
  An integration test compares them for every bucket size so they cannot drift apart.
- **No cache yet.** Caching and precomputed structures wait for profiling on real data.

## Consequences
- Very large graphs need a window for summary, subgraph, reachability and paths; this is documented
  in the contract and reported with advice, not hidden.
- Memory per request is bounded by the limit. Profiling at realistic sizes is a tracked follow-up.
