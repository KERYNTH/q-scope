# Temporal graph model (Topic 2) and its code identifiers

Status: draft. Strictness choices are explicit parameters (open question U2).

## Event stream
G_T = (V, 𝓔) with events e_i = (u_i, v_i, a_i, t_i, c_i), i.e. a transaction multigraph with t : E → time.

## Time window
For window_start ≤ window_end, the windowed graph is G[ws, we) containing exactly {e ∈ E : ws ≤ t(e) < we} and the vertices incident to them (or all of V, controlled by the request flag `include_isolated_accounts`; default false). Half-open windows make consecutive windows partition the timeline with no double counting:
[a,b) ∪ [b,c) = [a,c) and [a,b) ∩ [b,c) = ∅.

## Time-respecting path (temporal walk)
A sequence of edges (e_1,…,e_k) with dst(e_j) = src(e_{j+1}) and
- strict mode: t(e_1) < t(e_2) < … < t(e_k)  (default `ordering="strict"`)
- non-strict mode: t(e_1) ≤ … ≤ t(e_k)  (`ordering="non_strict"`)
Optionally all t(e_j) lie within a window and `maximum_hops` bounds k.
Why it matters: a static path may exist without any time-respecting path (A→B at time 5, B→C at time 3: static A⇝C exists, temporal does not). Temporal reachability is also non-symmetric and non-transitive in general.

## Temporal reachability from source s in window W
R(s, W, ordering) = {v : ∃ time-respecting path from s to v using edges in W} ∪ {s}.
Algorithm sketch: process edges in increasing t; maintain earliest arrival time per vertex; an edge (u,v,t) extends reachability if u is reachable with arrival time < t (strict) or ≤ t (non-strict). For ties in non-strict mode, edges with equal timestamps must be processed to a fixpoint. Complexity O(|E| log |E|) for sorting plus O(|E|) scan (strict). Verified in tests against exhaustive path enumeration on small random graphs.

## Path kinds (decided in M3)
- `simple`: no account appears twice (default).
- `walk`: accounts may repeat (cycles), but each transaction is used at most once, because a transaction happens once.
- `ordering = None` (API `temporal_mode=static`) ignores time and finds ordinary directed paths.
Paths are returned in a fixed order: lexicographic by the sequence of (timestamp, transaction id) of their edges. A search stops at `maximum_paths_returned` or `maximum_search_steps` and then reports `is_truncated`.

## Other definitions implemented
- Neighbourhood of c: accounts within `hop_count` undirected hops, added nearest first (ties by account id) up to `maximum_nodes_returned`; the subgraph contains every edge between two selected accounts (parallel edges kept).
- Activity bucket: UTC hour, day, week (Monday start) or month; totals are per currency, never summed across currencies; empty buckets are omitted.

## Code identifiers
`window_start`, `window_end`, `ordering` (`strict` | `non_strict`), `path_kind` (`simple` | `walk`), `maximum_hops`, `maximum_paths_returned`, `maximum_search_steps`, `filter_transactions_by_time_window`, `find_time_respecting_paths`, `compute_temporal_reachability`, `extract_neighbourhood`, `bucket_activity`, `compute_graph_summary`, `compute_account_degrees` (all in `backend/app/graph/`).

## How it is verified
Every algorithm is compared in property tests (`backend/tests/unit/graph/`) with `brute_force.py`, which enumerates all edge sequences and checks the definition literally, on random multigraphs with parallel edges and timestamp ties.

## Known limits
Date-only timestamps create many ties; strict ordering then excludes same-day chains. Timezone and clock-skew effects in source data are not modelled.
