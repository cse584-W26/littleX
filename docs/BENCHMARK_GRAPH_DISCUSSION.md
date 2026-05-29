# Benchmark Graph Discussion

Notes from walking through the benchmark charts and explaining the shape of
each curve. Three benchmarks covered: selectivity sweep, fan-out sweep, and
concurrent load. Includes the table layouts of the SQL baselines and a note on
the jac-scale HPA situation.

---

## Benchmark 1: Core Topology Index — Selectivity Sweep

**Setup:** fan-out fixed at 200. Selectivity (% of edges that are the target
`Follow` type) swept from 50% → 2%. Lower selectivity = more noise edges per
Follow edge.

### Why SQLAlchemy and PG hand-tuned are flat across all selectivity values

SQL is **topology-blind by design**. The `follows` table only contains Follow
relationships:

```sql
SELECT tweets.* FROM follows
JOIN tweets ON tweets.author_id = follows.followee_id
WHERE follows.follower_id = :user_id
```

Like edges, Channel memberships, Post edges — they live in **completely
different tables** and never appear in this query. The noise doesn't exist
from SQL's perspective. Selectivity changes have zero effect because the
query always scans only the `follows` table, regardless of how many other
edge types exist in the graph.

The flat line is the **fixed cost floor**: connection overhead + query
parse/plan + N-row fetch. At fan-out=200, even 100 rows is small enough that
result set size doesn't move the needle.

### Why Neo4j converges to a minimum (doesn't go flat)

Neo4j uses a **graph storage model** — all relationship types live in the
same adjacency structure. Even with Cypher filtering
(`MATCH (p)-[:FOLLOWS]->(f)`), the planner still pays some traversal cost
proportional to the number of actual Follow edges it finds. At lower
selectivity there are genuinely fewer Follow edges to return, so the query
gets slightly cheaper — it converges to a floor (query overhead + index
lookup) but doesn't go completely flat.

### Key insight

The topology index in Jac is architecturally **recovering the selectivity
benefit that SQL gets for free from table normalization**. SQL never had the
noise problem because it segregates edge types into tables. Jac stores all
edges together (graph adjacency), so without the index you scan all 200 edges
to find 4 Follow edges. The New SAM index restores `O(1)` lookup by edge
type — which is why New SAM / Filter Pushdown curves slope so steeply at low
selectivity.

---

## Benchmark 1b: Core Topology Index — Fan-out Sweep

**Setup:** selectivity fixed at ~5% for Jac/Neo4j; SQL fixed at
tweets/followee = 3. Fan-out swept 50 → 500.

### Why Neo4j's latency is roughly flat / slightly decreasing

Two compounding reasons:

**1. Labeled relationship index makes fan-out irrelevant.** Neo4j stores
relationships as per-node, per-type doubly-linked chains at the storage
layer. When Cypher executes `MATCH (p)-[:FOLLOWS]->(f)`, it jumps directly
to the FOLLOWS chain for that node — it never touches Like, Member, or
ChannelPost relationships. This is structurally similar to why SQLAlchemy
is flat: **total fan-out doesn't matter, only the FOLLOWS chain length
does.**

**2. JVM warm-up artifact.** The benchmark sweeps fan-out sequentially
(50 → 100 → 200 → 400 → 500). By the time the later, larger fan-out runs
execute, Neo4j's JVM has fully JIT-compiled the hot Cypher query path. The
early fan-out=50 measurements pay a cold JIT cost that inflates them
slightly, creating the apparent downward slope. A fully warmed Neo4j would
likely show a flat or very gently rising line.

### Why SQLAlchemy scales so badly with fan-out (~15ms → ~200ms)

The benchmark holds tweets-per-followee constant at 3, so:

- fan-out 50 → ~2-3 followees → ~6-9 tweets to JOIN
- fan-out 500 → ~25 followees → ~75 tweets to JOIN

SQLAlchemy's `load_feed` query:

```sql
SELECT tweets.* FROM follows
JOIN tweets ON tweets.author_id = follows.followee_id
WHERE follows.follower_id = :user_id
ORDER BY tweets.created_at DESC
LIMIT 20
```

The JOIN result set grows linearly with followees × tweets/followee. The
**`ORDER BY created_at` is the killer** — it requires materializing the full
JOIN cross-product before truncating to LIMIT 20. No index helps once the
join is in-flight.

### Why Jac (New SAM / Filter Pushdown) doesn't have this problem

The topology index fetches only the node IDs it needs, bulk-loads them in
one shot, and the sort happens on already-materialized objects in memory.
The cost is dominated by the bulk fetch latency, not a growing JOIN surface.

This is the graph-vs-relational impedance mismatch: **relational joins
aggregate before filtering, graph traversal filters before aggregating.**

---

## Table Layouts of the SQL Baselines

### SQLAlchemy (ORM-derived)

```
user            tweet           following (assoc)    likes (assoc)     comment
──────────      ──────────      ─────────────────    ──────────────    ──────────
id (PK)         id (PK)         followee_id (PK,FK)  tweet_id (PK,FK)  id (PK)
handle          content         follower_id (FK)     user_id (FK)      handle
username (UQ)   author_id (FK)  ↳ idx on            ↳ idx on          content
password        created_at       follower_id         user_id          tweet_id (FK)
bio             ↳ idx on                                              created_at
created_at       author_id
                ↳ idx on
                 created_at
```

Standard normalized tables. Indexes are manually reasoned — the code comments
explicitly note that composite PKs only index the leading column, so trailing
columns need separate indexes.

### Hand-tuned (psycopg3 + raw SQL)

Same normalized tables but **two key differences** that explain the ~2x
speedup over SQLAlchemy:

**1. Covering index on tweets** ([schema.sql](littleX_postgres_handtuned/src/schema.sql)):

```sql
CREATE INDEX idx_tweets_author_created
    ON tweets (author_id, created_at DESC) INCLUDE (content);
```

This is *the* critical optimization. `load_feed`'s per-followee tweet fetch
is now an **index-only scan** — Postgres never touches the heap because
`content` is embedded in the index leaf.

**2. GIN trigram index on tweet content:**

```sql
CREATE INDEX idx_tweets_content_trgm
    ON tweets USING gin (content gin_trgm_ops);
```

This is why hand-tuned search is fast — `ILIKE '%query%'` hits the GIN index
instead of a sequential scan. SQLAlchemy has no equivalent.

### Why hand-tuned is ~2x faster than SQLAlchemy on feed load

SQLAlchemy has separate indexes on `(author_id)` and `(created_at)` — two
separate indexes, so the feed query either uses one or the planner merges
them. Hand-tuned's composite covering index does the sort and the column
projection in a **single index-only scan** — no heap I/O at all.

Same query, same tables, but one schema forces a heap fetch per row and the
other doesn't.

---

## Benchmark 3: Concurrent Load Test (read-only)

**Setup:** sweep concurrent users from 1 → 20. Measure throughput (req/s)
and p50 latency.

Three distinct groups in the results:

### Group 1: Jac (all three variants) — flat bottom, catastrophic latency

All three Jac curves are **indistinguishable**: ~10-15 req/s regardless of
concurrency, latency blowing up from ~85ms to ~1500ms at 20 users.

This is the **single-threaded runtime problem**. The jac-scale backend
processes one request at a time. Under concurrency, requests don't execute
in parallel — they **queue**. So:

- Throughput stays capped at ~12 req/s no matter how many clients hit it
- Latency = queue_depth × per_request_time, which grows linearly with
  concurrent users
- The topology index provides zero benefit here — all three variants hit
  the same wall

This is why the index wins in Benchmarks 1 and 2 don't translate to
production usefulness under concurrent load.

### Group 2: PG hand-tuned — scales with concurrency

Starts at ~200 req/s, climbs to **~760 req/s at 10 users**, stays ~710 at
20. Latency stays flat: 6ms → 12ms → 30ms.

This is **connection pool + Postgres MVCC** working as designed. Each
concurrent request gets its own pooled connection and runs in parallel
inside Postgres. More concurrent users = more parallelism = higher
throughput, up to the pool ceiling (30 connections). The covering index
keeps each query cheap so the gains compound.

### Group 3: SQLAlchemy flattens, Neo4j degrades

**SQLAlchemy** climbs to ~200 req/s then flattens. The ORM layer adds
per-request overhead (object hydration, relationship loading) that caps
throughput even though the DB layer could go faster.

**Neo4j** starts at ~620 req/s with 1 user (high JVM single-thread
performance) but **drops under load** to ~535 req/s at 20 users. The p50
latency jumps from ~2ms to ~30ms. Neo4j's transaction model and JVM GC
pause under concurrent contention — it's optimized for read-heavy
single-client scenarios, not high-concurrency throughput.

### The throughput ceiling summary

| System | Throughput ceiling | Why |
|---|---|---|
| Jac (all variants) | ~12 req/s | Single-threaded runtime |
| SQLAlchemy | ~200 req/s | ORM overhead cap |
| Neo4j | ~620 req/s (1 user) → degrades | JVM / transaction contention |
| PG hand-tuned | ~760 req/s (scales) | Pool + MVCC + covering index |

The topology index is irrelevant to this benchmark. The bottleneck is
entirely above the index layer — it's the runtime's inability to serve
requests concurrently.

---

## The Jac Concurrency Bottleneck is a Deployment Gap, Not a Runtime Limit

A natural question: shouldn't the k8s deployment handle concurrency via
replica pods and horizontal scaling?

**The deployment currently runs a single pod.** `deploy.sh` calls:

```bash
jac start main.jac --no-dev --no_client --scale --experimental &
```

`--scale` delegates pod management to jac-scale's internal Kubernetes
integration. The current `jac.toml` only sets `jaseci_repo_url` and
`jaseci_branch` under `[plugins.scale.kubernetes]`, so jac-scale uses its
defaults — which include `min_replicas = 1`.

### HPA is fully supported — just not configured

`KubernetesConfig` in jac-scale exposes these fields with defaults:

```
min_replicas: int = 1
max_replicas: int = 3
cpu_utilization_target: int = 50
```

And `targets/kubernetes/hpa/hpa.jac` creates a real
`V2HorizontalPodAutoscaler` backed by `AutoscalingV2Api`. It's not a stub —
it's wired to the Kubernetes autoscaling API.

### How to enable it

Add to `jac.toml`:

```toml
[plugins.scale.kubernetes]
jaseci_repo_url = "https://github.com/cse584-W26/jaseci.git"
jaseci_branch = "main"
min_replicas = 2
max_replicas = 10
cpu_utilization_target = 60
```

This should break the ~12 req/s ceiling and make the concurrent load
benchmark much more competitive.

### Caveat for benchmarking fairness

HPA scale-up takes 15-60 seconds. For the concurrent load test to be fair,
you'd want to either:

1. Set `min_replicas` equal to the concurrency level so pods are pre-warmed,
   not scaling mid-benchmark, or
2. Run a warm-up pass before measuring

Otherwise you'll still see queue buildup as the benchmark hits 20 concurrent
users before the pods are ready.

### Why this matters for the thesis framing

The current throughput result is testing **single-replica Jac against a
multi-connection Postgres**. That's not an apples-to-apples concurrency
comparison. The research overview's "single-threaded runtime bottleneck"
should more precisely be called a **deployment configuration gap** — the
runtime is single-threaded per pod, but horizontal pod scaling is the
standard Jac answer and it's available out of the box.
