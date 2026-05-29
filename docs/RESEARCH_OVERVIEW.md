# LittleX Research Overview — Jac Graph Topology Index

## Thesis

> **Jac abstracts the database away.** You write nodes, edges, and walkers —
> no schemas, no indexes, no query plans, no ORM, no connection strings — and
> you get **comparable performance to hand-tuned alternatives** (SQLAlchemy on
> Postgres, Neo4j) on the same workloads.

The value proposition is **the abstraction itself**: a developer writing a
LittleX-style social app in Jac never opens a SQL console, never writes a
Cypher query, never designs an index, and never tunes a JOIN. The runtime
handles persistence, caching, and traversal. The research question is whether
that abstraction is *free* — i.e., whether a developer pays a performance
penalty for not hand-writing the database layer.

To answer that, we need to (a) make the Jac runtime actually fast on the
graph operations real apps care about, and (b) measure it head-to-head
against what a developer *would* have written by hand. The performance work
is a **graph topology index** layered on top of Jac's Scale-Aware Memory
(SAM) that lets a walker decide *which node IDs to fetch* before it
materializes them, and then **bulk-fetches** those nodes from the tiered
memory hierarchy (L1 in-process → L2 Redis → L3 Mongo). The index + bulk
fetch collapse the per-hop "walk-then-load" pattern into a single vectorized
lookup, which is the dominant cost for feed-load style queries on a social
graph. This is what lets the abstraction stay fast without the developer
having to know it exists.

LittleX (a minimal X/Twitter clone with `Profile`, `Tweet`, `Channel`,
`Follow`, `Like`, `Post`, `Member`, `ChannelPost`) is the vehicle for
measuring this contribution against two external baselines built on the same
schema and workloads:

- **SQLAlchemy** — traditional relational backend, no graph index, hand-tuned
  SQL JOIN / WHERE queries.
- **Neo4j** — a mature production graph database in its natural indexed
  configuration (no artificial OFF mode).

## Implementations Compared

| Label | Backend | Index | Lookup cost per hop |
|---|---|---|---|
| **Naive SAM** | Jac + MongoDB + Redis | Binary-blob adjacency list | `O(edges)` linear scan |
| **New SAM** | Jac + MongoDB + Redis | Dict-based sparse adjacency matrix | `O(1)` dict lookup |
| **Filter Pushdown** | Jac + MongoDB + Redis | New SAM + compiler fusion of `[-->(?:Type)]` filters | `O(1)` lookup + pre-query type filter |
| **SQLAlchemy** | SQLAlchemy + Postgres | None | SQL JOIN / WHERE |
| **Neo4j** | Neo4j (in-cluster) | Native graph indexes + label constraints | Cypher planner |

The **Naive SAM → New SAM → Filter Pushdown** progression is the research
contribution. SQLAlchemy and Neo4j are fixed external floors that answer *"how
close does Jac with the topology index come to mature, hand-written systems on
the same workload?"*

## Key Idea: Graph Topology Index + Bulk Fetch

A Jac walker traversing `Profile -> Follow -> Profile -> Tweet` for a feed
load normally pays two costs per hop:

1. **Walk cost**: decide which outgoing edges to follow (most are noise —
   channels, likes, memberships).
2. **Load cost**: materialize each chosen neighbor from tiered memory, one
   round-trip at a time.

The topology index reshapes this as:

1. **Index lookup**: one `O(1)` query into the dict-based SAM returns the
   set of node IDs reachable via a specific edge type and target archetype.
2. **Bulk fetch**: a single `bulk_get()` call pulls all of those node IDs
   from L1/L2/L3 at once, amortizing round-trip latency.

The **Filter Pushdown** compiler pass extends this by detecting
`[profile-->(?:Tweet)]` patterns in user-written Jac code and rewriting them
to invoke the index with the type filter *before* nodes are loaded, rather
than filtering *after* a full traversal. This prevents inefficient patterns in
user code from degrading to a full walk.

## Reframing the Baselines

Because the thesis is about the *abstraction*, the baselines aren't competitors
to beat — they're the work a developer would have done *manually* if Jac
didn't exist:

- **SQLAlchemy + Postgres** — what a developer writes when they reach for a
  relational DB: schemas, ORM models, explicit joins, hand-tuned queries.
- **Neo4j** — what a developer writes when they reach for a "proper" graph
  DB: label constraints, Cypher, native graph indexes.

Each baseline is a **floor** representing the mature, hand-written option.
Jac's goal is to land *on or near* that floor while the developer writes
none of that code. "Comparable" is the win condition — a 400x speedup on
feed load is a nice bonus from the topology index, but the research claim
is that **you don't have to give up performance to get the abstraction.**

## Why LittleX?

LittleX is small enough to be an entire benchmark harness but exposes the
graph patterns that make social platforms hard to index generically:

- **Mixed edge types on the same source node** — Follow / Like / Post /
  Member / ChannelPost edges all fan out from `Profile`, so a naive traversal
  loads mostly noise for any given query.
- **Long-tail fan-out** — from Lurkers (follow 5) to Bots (follow 10,000).
- **Multi-hop patterns** that matter in the real world: feed load
  (`Profile -> Follow -> Profile -> Post -> Tweet`), profile view, channel
  browsing, hashtag search.

## Fairness / Deployment Topology

Jac's jac-scale deployment runs on Kubernetes (minikube) with MongoDB (L3)
and Redis (L2, 200MB LRU). Every L1 miss therefore pays one in-cluster
network hop, and a cold read pays two (Redis MGET + Mongo query).

For Neo4j and SQLAlchemy to be comparable baselines, they are deployed into
the **same Kubernetes cluster** and reached via the same
`benchmark host → kubectl port-forward → ClusterIP → backend pod` path. Running
Neo4j as a local Docker container would give it zero network hops while Jac
pays one or two, inflating Jac's relative latency by 2-10x purely from
deployment topology — that is a deployment tax, not an abstraction tax, and
it is explicitly avoided.

## Benchmark Suite

Seven benchmarks, each targeting a real-world usage pattern:

| # | Name | What it measures | Real-world analogue |
|---|---|---|---|
| 1 | Core Topology Index (selectivity × fan-out sweep) | Feed-load latency + L1 nodes loaded, as a function of selectivity (edge noise) and fan-out (graph width) | Home feed load |
| 2 | User Archetype Sweep | Does the index generalize across Lurker / Celebrity / Power User / Bot / Channel Admin? | Long-tail user mix |
| 3 | Concurrent Load | Throughput (req/s) and p50 latency at 1 / 5 / 10 / 20 concurrent users, read-only + mixed | Production throughput ceiling |
| 4 | Write-then-Read Visibility | Can you see a tweet you just posted / a new follow's tweets? (latency + %-visible) | Write propagation correctness |
| 5 | Graph Operations Beyond Feed | `get_profile`, `get_trending`, `get_channels`, `delete_tweet` latency | Non-feed user-facing paths |
| 6 | Search Query Selectivity | Does content filter latency scale with selectivity, or stay flat? | `#hashtag` search |
| 7 | Cache Behavior | Shared cache benefit across users; temporal decay after idle | Multi-user cache locality |

## Headline Results (from existing reports)

The framing below is *"does Jac's abstraction cost the developer
performance?"* — not *"does Jac beat the baselines?"*. Wins are evidence the
abstraction is free; losses are where the abstraction still has a tax to pay.

### Where the abstraction is free (or better than free)

- **Feed speedup**: up to **439.8x** at 500 fan-out / 1% selectivity
  (New SAM vs no-index baseline). Sub-millisecond feed loads (0.5 ms) where
  SQLAlchemy takes **~1010 ms**. See
  [CROSS_IMPLEMENTATION_ANALYSIS.md](CROSS_IMPLEMENTATION_ANALYSIS.md).
- **Memory reduction**: **99.3%** L1 node reduction at extreme selectivity
  (1003 nodes → 7 nodes loaded).
- **Profile scalability**: `get_profile` flat at ~8 ms regardless of follower
  count (50–500); SQLAlchemy scales linearly from 25 ms to 175 ms.
- **Archetype sweep**: New SAM speedup compounds with scale (~3x at 0.1x
  scale → ~13x at 0.5x scale), while Naive SAM stays flat at ~2x.
- The **New SAM → Filter Pushdown** delta is small on the benchmark walkers
  because `bench_feed` already calls the index API directly — the compiler
  fusion primarily protects user-written walkers that use `[-->(?:Type)]`
  patterns without manually invoking the index.

### Where the abstraction still has a tax

- **Throughput**: SQLAlchemy delivers **~45 req/s** vs **~12 req/s** for all
  three Jac variants. This is a **single-threaded runtime** bottleneck in
  the Jac backend, not an index issue — no index variant improves it.
- **Follow-then-read visibility**: 0% in *all* Jac implementations (a cache
  invalidation bug when a new Follow edge is created), 100% in SQLAlchemy.
- **Content-filter search**: Jac is flat at ~160 ms regardless of selectivity
  because the content filter is applied *after* the full graph traversal.
  SQLAlchemy pushes the filter into the WHERE clause and drops to 16 ms for
  `#nonexistent`. This is the next architectural gap to close.
- **Warm-cache write regression** in New SAM (107 ms vs 13 ms) from MRO
  fan-out maintenance — gone in Filter Pushdown (14.5 ms), so it's a specific
  New SAM build issue rather than inherent to the dict-based index.

## Repository Layout (research artifacts)

| Path | Purpose |
|---|---|
| [`../littleX_FULLSTACK/`](../littleX_FULLSTACK/) | Jac reference implementation (Naive SAM / New SAM / Filter Pushdown builds) — the system under test. Deployed on Kubernetes via `deploy.sh`. |
| [`../littleX_sqlalchemy/`](../littleX_sqlalchemy/) | SQLAlchemy baseline with the same API surface as `littleX_FULLSTACK`. Deployed in-cluster via [`deploy_sqlalchemy_k8s.sh`](../littleX_sqlalchemy/deploy_sqlalchemy_k8s.sh). |
| [`../littleX_sqlalchemy_jac/`](../littleX_sqlalchemy_jac/) | Jac-side benchmark drivers for the SQLAlchemy backend. |
| [`../littleX-benchmarks/`](../littleX-benchmarks/) | Benchmark harness — `bench_evaluation.py`, `bench_filter_pushdown.py`, `bench_archetypes.py`, `bench_concurrent.py`, `bench_write_read.py`, `bench_graph_ops.py`, `bench_search.py`, `bench_cache.py`. Per-backend result folders: `Naive_SAM/`, `New_SAM/`, `Filter_Pushdown/`, `Neo4j/`. |
| [`../littleX-benchmarks/generate_comparison_charts_v2.py`](../littleX-benchmarks/generate_comparison_charts_v2.py) | **Canonical chart generator** — regenerates all 12 charts in [EVALUATION_ANALYSIS.md](EVALUATION_ANALYSIS.md) into `comparison_charts_v2/`. |
| [`../littleX-benchmarks/Neo4j/`](../littleX-benchmarks/Neo4j/) | Neo4j baseline — schema, init, and one-to-one ports of the Jac benchmarks. Deployed in-cluster via [`deploy_neo4j_k8s.sh`](../littleX-benchmarks/Neo4j/deploy_neo4j_k8s.sh). |
| [`BENCHMARK_REPORT.md`](BENCHMARK_REPORT.md) | Narrative report of the 7 benchmarks (Jac vs SQLAlchemy). |
| [`CROSS_IMPLEMENTATION_ANALYSIS.md`](CROSS_IMPLEMENTATION_ANALYSIS.md) | Detailed cross-implementation comparison including Filter Pushdown deltas. |
| [`../archive/`](../archive/) | Superseded/exploratory material kept for provenance (older chart sets, overnight runs, stale plans). Not needed to reproduce the report. |

## Open Questions / Next Steps

1. **Close the content-filter gap** — push content predicates into the
   topology index (or co-locate them with the bulk-fetch path) so that
   `#rare` searches drop to the same sub-linear cost SQLAlchemy gets from a
   `WHERE` clause. This is the largest remaining architectural gap.
2. **Throughput ceiling** — the single-threaded jac-scale runtime caps all
   three index variants at ~12 req/s. Until this is addressed (async
   processing, horizontal pod scaling), per-query latency wins don't
   translate into production throughput wins over SQLAlchemy.
3. **Follow-then-read cache invalidation bug** — correct the cache
   invalidation path so a newly added Follow edge propagates to the feed.
   Affects all three Jac variants equally, so it is a runtime bug rather
   than an index regression.
4. **Filter Pushdown demonstration workload** — build a benchmark that
   exercises `[-->(?:Type)]` patterns in user-written walker code (not the
   `bench_feed` walker that already calls the index API directly), so the
   compiler fusion has something to fuse and its contribution can be
   measured in isolation.
