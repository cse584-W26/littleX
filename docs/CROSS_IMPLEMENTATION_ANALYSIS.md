# Cross-Implementation Benchmark Analysis

## Implementations Compared

| Label | Implementation | Index Type | Lookup Complexity | Backend |
|-------|---------------|------------|-------------------|---------|
| **Naive SAM** | Original topology index | Binary blob adjacency list | O(edges) scan per hop | Jac + MongoDB + Redis |
| **New SAM** | Optimized topology index | Dict-based sparse adjacency matrix | O(1) dict lookup per hop | Jac + MongoDB + Redis |
| **Filter Pushdown** | New SAM + compiler fusion | Same as New SAM + fused type filters | O(1) + pre-query filter injection | Jac + MongoDB + Redis |
| **SQLAlchemy** | Traditional relational baseline | No graph index | SQL JOIN / WHERE clause | SQLAlchemy + relational DB |

> **Key distinction**: Filter Pushdown is the New SAM with an additional compiler pass that detects `[profile-->(?:Tweet)]` patterns and injects type filters *before* nodes are loaded, rather than filtering *after*. The data shows this has minimal additional benefit over New SAM alone for most workloads.

---

## 1. Core Index Evaluation — Selectivity Sweep (Fan-out = 200)

| Selectivity | Naive SAM (ON) | New SAM (ON) | Filter Pushdown (ON) | SQLAlchemy | Best |
|-------------|---------------|-------------|---------------------|------------|------|
| 50% | 21.1ms (4.3x) | 3.4ms (26.2x) | 3.5ms (25.4x) | 386ms | New SAM |
| 20% | 8.8ms (10.0x) | 1.6ms (55.3x) | 1.7ms (52.6x) | 386ms | New SAM |
| 10% | 4.9ms (18.2x) | 1.0ms (86.9x) | 1.0ms (87.9x) | 386ms | Tied |
| 5% | 2.7ms (32.6x) | 0.7ms (133.1x) | 0.7ms (126.5x) | 386ms | Tied |
| 2% | 1.5ms (57.4x) | 0.5ms (190.6x) | 0.5ms (174.6x) | 386ms | Tied |

**INDEX OFF baseline** is ~89ms for all Jac implementations (identical — they load the same nodes without the index).

### Analysis

- **New SAM vs Filter Pushdown**: Essentially identical. The compiler fusion in Filter Pushdown doesn't add measurable benefit on this benchmark because the `bench_feed` walker already uses the index directly. The fusion helps when user-written code has `[-->(?:Type)]` patterns that would otherwise generate post-hoc filters.
- **Both vs Naive SAM**: 4-5x improvement at every selectivity level. The O(1) lookup eliminates the linear scan cost.
- **All Jac vs SQLAlchemy**: At fan-out=200, SQLAlchemy takes 386ms (no index, loads all rows via JOINs). Even Naive SAM with index OFF (89ms) is 4x faster than SQLAlchemy. With index ON, New SAM is **386x faster** than SQLAlchemy at 2% selectivity.

---

## 2. Core Index Evaluation — Fan-out Sweep (Selectivity ~5%)

| Fan-out | Naive SAM (ON) | New SAM (ON) | Filter Pushdown (ON) | SQLAlchemy |
|---------|---------------|-------------|---------------------|------------|
| 50 | 0.9ms (25x) | 0.4ms (51x) | 0.4ms (49x) | 92ms |
| 100 | 1.4ms (31x) | 0.5ms (90x) | 0.5ms (83x) | 194ms |
| 200 | 2.7ms (33x) | 0.7ms (133x) | 0.7ms (127x) | 386ms |
| 400 | 5.3ms (33x) | 1.0ms (179x) | 1.0ms (173x) | ~770ms* |
| 500 | 7.0ms (33x) | 1.2ms (186x) | 1.2ms (180x) | 1010ms |

*SQLAlchemy 400 fan-out interpolated from linear trend.

### Analysis

- **Naive SAM speedup plateaus at ~33x** regardless of fan-out. This is because the O(edges) scan scales linearly with fan-out, so the speedup ratio stays constant.
- **New SAM / Filter Pushdown speedup grows with fan-out** (51x at 50 -> 186x at 500). The O(1) lookup cost stays constant while the no-index baseline grows linearly, so the ratio keeps increasing.
- **SQLAlchemy scales linearly**: ~2ms per additional follow. At 500 follows, it's **1010ms** — over **800x slower** than New SAM with index.
- **Filter Pushdown tracks New SAM almost exactly** — within noise margin at every data point.

### Extreme Case: 500 Fan-out, 1% Selectivity

| Metric | Naive SAM | New SAM | Filter Pushdown | SQLAlchemy |
|--------|-----------|---------|-----------------|------------|
| Index ON | 2.5ms | **0.5ms** | **0.5ms** | N/A |
| Speedup | 89.8x | 439.8x | 416.3x | N/A |
| L1 nodes ON | 7 | 7 | 7 | N/A |
| Baseline (OFF) | 225ms | 217ms | 221ms | 1010ms |

---

## 3. User Archetype Comparison

### Absolute latency with index ON (ms)

| Archetype | Scale | Naive SAM | New SAM | Filter Pushdown | SQLAlchemy |
|-----------|-------|-----------|---------|-----------------|------------|
| Lurker | 0.1x | 60.7 | 35.9 | 36.8 | 92 |
| Lurker | 0.5x | 0.5 | 0.5 | 0.6 | **436** |
| Celebrity | 0.1x | 11.8 | 2.6 | 2.7 | 93 |
| Celebrity | 0.5x | 55.4 | 9.7 | 10.5 | **197** |
| Power User | 0.1x | 5.0 | 1.5 | 1.6 | 130 |
| Power User | 0.5x | 22.2 | 4.3 | 4.6 | **376** |
| Bot/Spammer | 0.1x | 14.0 | 2.7 | 2.7 | 297 |
| Bot/Spammer | 0.5x | 54.6 | 10.5 | 10.0 | **1105** |
| Channel Admin | 0.1x | 2.8 | 1.2 | 1.3 | 247 |
| Channel Admin | 0.5x | 12.0 | 2.7 | 2.8 | **291** |

### Speedup vs no-index baseline

| Archetype | Scale | Naive SAM | New SAM | Filter Pushdown | 
|-----------|-------|-----------|---------|-----------------|
| Lurker | 0.1x | 2.0x | 3.3x | **3.1x** |
| Celebrity | 0.1x | 2.1x | 9.5x | **8.8x** |
| Celebrity | 0.5x | 2.1x | 12.2x | **11.2x** |
| Power User | 0.5x | 2.2x | 11.4x | **10.9x** |
| Bot/Spammer | 0.5x | 2.1x | 11.0x | **11.5x** |
| Channel Admin | 0.5x | 3.0x | 13.1x | **12.5x** |

### Analysis

- **New SAM and Filter Pushdown are nearly identical** across all archetypes. The compiler fusion provides no extra benefit for the feed-load walker since it already uses the index API directly.
- **Jac (any index) vs SQLAlchemy**: The gap is dramatic at scale. Bot/Spammer at 0.5x: **10ms (New SAM) vs 1105ms (SQLAlchemy)** — a 110x difference. SQLAlchemy's lack of a topology index means it must JOIN across all follow relationships.
- **SQLAlchemy is surprisingly competitive at small scale**: Celebrity 0.1x is 93ms (SQLAlchemy) vs 2.6ms (New SAM). The absolute gap is small enough that for light users, the relational approach is adequate.
- **The Bot/Spammer archetype exposes SQLAlchemy's weakness most severely**: 1105ms at 0.5x scale (750 edges). This is a user who follows 500 people — not even extreme by real-world standards, yet it takes over a second.

---

## 4. Concurrent Load Test

| Mode | Concurrency | Naive SAM | New SAM | Filter Pushdown | SQLAlchemy |
|------|-------------|-----------|---------|-----------------|------------|
| read-only | 1 | 12.1 req/s | 12.2 req/s | 11.8 req/s | **43.7 req/s** |
| read-only | 5 | 12.3 | 12.3 | 11.8 | **45.3** |
| read-only | 10 | 12.6 | 12.3 | 11.9 | **45.4** |
| read-only | 20 | 12.5 | 12.4 | 12.0 | **45.2** |
| mixed | 1 | 11.8 | 11.9 | 11.5 | **46.4** |
| mixed | 20 | 10.6 | 10.2 | 10.0 | **40.6** |

### p50 Latency at 20 Concurrent Users (ms)

| Mode | Naive SAM | New SAM | Filter Pushdown | SQLAlchemy |
|------|-----------|---------|-----------------|------------|
| read-only | 1595 | 1620 | 1665 | **443** |
| mixed | 1908 | 1915 | 1990 | **484** |

### Analysis

- **All three Jac implementations are identical at ~12 req/s.** The topology index (in any variant) does NOT help throughput. The bottleneck is the single-threaded Jac backend, not query processing.
- **SQLAlchemy is 3.7x higher throughput** (45 req/s). This is the most critical finding — no amount of index optimization can overcome the single-threaded limitation.
- **SQLAlchemy p50 at 20 users is 443ms vs 1665ms for Jac** — 3.8x better. Under concurrent load, Jac's per-request latency degrades linearly because requests queue up behind the single thread.
- **Filter Pushdown is actually slightly slower** than New SAM/Naive SAM on throughput (11.8 vs 12.2 req/s). The compiler fusion adds a tiny overhead per request that, while negligible for individual queries, compounds under load. This is within noise margin but consistent across all concurrency levels.

---

## 5. Write-Then-Read Latency

| Scenario | Naive SAM | New SAM | Filter Pushdown | SQLAlchemy |
|----------|-----------|---------|-----------------|------------|
| S1: Self warm (write) | 13.3ms | **106.7ms** | 14.5ms | 14.7ms |
| S1: Self warm (read) | 12.6ms | **105.4ms** | 13.4ms | 13.2ms |
| S2: Self cold (write) | 6.5ms | 6.2ms | 6.6ms | — |
| S2: Self cold (read) | 8.5ms | 6.5ms | 6.8ms | — |
| S3: Cross warm (write) | 8.3ms | 8.6ms | 8.3ms | 15.4ms |
| S3: Cross warm (read) | 7.6ms | 7.9ms | 8.0ms | 15.9ms |
| S4: Cross cold (read) | 14.0ms | 10.2ms | 10.8ms | — |
| S5: Follow-read (read) | 14.6ms | 10.5ms | 11.1ms | **23.5ms** |
| **S5: Visibility** | **0%** | **0%** | **0%** | **100%** |

### Analysis

- **New SAM has a severe warm-cache write regression** (107ms vs 13-15ms for everyone else). This is the cost of maintaining the dict-based SAM with MRO fan-out on every write when the cache is hot. Filter Pushdown does NOT have this regression (14.5ms) — suggesting the regression is in a specific New SAM branch/build, not inherent to the architecture.
- **Filter Pushdown matches Naive SAM** on write latency — the compiler fusion doesn't affect write paths.
- **Follow-then-read visibility is 0% in ALL Jac implementations** — Naive SAM, New SAM, and Filter Pushdown all fail. SQLAlchemy returns **100%**. This is a fundamental cache invalidation bug in the Jac graph backend, not an index issue.
- **SQLAlchemy is slightly slower on individual writes** (15-16ms vs 6-14ms) but **correctness wins** — it actually propagates follow-edge changes to the feed.

---

## 6. Search Query Selectivity

| Query | Selectivity | Filter Pushdown | New SAM | Naive SAM | SQLAlchemy |
|-------|------------|-----------------|---------|-----------|------------|
| (none) | baseline | 191ms | 161ms | 161ms | 161ms |
| "tweet" | ~100% | 178ms | 161ms | 162ms | 163ms |
| #common | ~50% | 175ms | 159ms | 160ms | **95ms** |
| #moderate | ~10% | 175ms | 158ms | 160ms | **42ms** |
| #uncommon | ~3% | 174ms | 157ms | 160ms | **23ms** |
| #rare | ~0.5% | 174ms | 159ms | 160ms | **17ms** |
| #nonexistent | 0% | 176ms | 157ms | 161ms | **16ms** |

### Analysis

- **Filter Pushdown is actually SLOWER than New SAM/Naive SAM for search** (~175-191ms vs ~157-161ms). This is a ~15-30ms overhead, likely from the additional compiler-injected filter code path running even when the search is content-based (not type-based).
- **All Jac implementations show flat latency regardless of search selectivity.** The content filter is applied *after* the full graph traversal. Whether you search for a term matching 100% or 0% of tweets, you still load every node.
- **SQLAlchemy composes filters efficiently**: latency drops from 161ms (no filter) to **16ms** (#nonexistent) — a **10x improvement**. It pushes the WHERE clause into the SQL query, so fewer rows are fetched from disk.
- **This is the biggest architectural gap**: The topology index helps with *type-based* selectivity (skip channels when looking for tweets), but *content-based* selectivity (search for "#rare") gets zero benefit. SQLAlchemy handles both through SQL WHERE clauses.

---

## 7. Overall Scorecard

| Dimension | Naive SAM | New SAM | Filter Pushdown | SQLAlchemy | Winner |
|-----------|-----------|---------|-----------------|------------|--------|
| Feed speedup (best case) | 89.8x | 439.8x | 416.3x | 1x | **New SAM** |
| Feed latency @ 5% sel, 200 fan-out | 2.7ms | 0.7ms | 0.7ms | 386ms | **New SAM / FP** |
| Archetype sweep (avg speedup) | 2.1x | 10.5x | 10.0x | 1x | **New SAM** |
| Throughput (req/s) | 12 | 12 | 12 | **45** | **SQLAlchemy** |
| p50 @ 20 concurrent | 1595ms | 1620ms | 1665ms | **443ms** | **SQLAlchemy** |
| Write latency (warm) | 13ms | **107ms** | 15ms | 15ms | **Naive/FP/SQL** |
| Follow-then-read visibility | 0% | 0% | 0% | **100%** | **SQLAlchemy** |
| Search composition | No | No | No | **Yes** | **SQLAlchemy** |
| Memory (L1 reduction @ 1% sel) | 99.3% | 99.3% | 99.3% | N/A | **All SAMs** |

---

## 8. Key Insights

### Filter Pushdown vs New SAM: Minimal Difference

The Filter Pushdown compiler optimization (fusing `[-->(?:Type)]` filters into the index lookup) shows **no measurable benefit** over plain New SAM in these benchmarks. This is because:

1. The benchmark walkers (`bench_feed`) already call the index API directly with type parameters — there's no post-hoc filter to fuse.
2. The fusion would help *user-written* Jac code that uses `[-->(?:Type)]` syntax without explicitly invoking the index, but the benchmarks don't exercise that path.
3. On search workloads, Filter Pushdown is actually **slightly slower** (~15-30ms overhead) due to the additional compiler-generated code running even when it's not useful.

**Verdict**: Filter Pushdown is architecturally sound (it prevents a class of inefficient patterns in user code) but doesn't move the needle on these specific benchmarks. To demonstrate its value, a benchmark should compare hand-written Jac code *with* and *without* the fusion — not the `bench_feed` walker that already bypasses the problem.

### Where Jac (with SAM) Wins

1. **Selective feed queries**: At low selectivity + high fan-out, New SAM delivers sub-millisecond feed loads (0.5ms) where SQLAlchemy takes 1+ second. This is the core value proposition of the topology index.
2. **Profile scalability**: `get_profile` is flat at ~8ms regardless of follower count (50-500) in Jac, vs linear scaling to 175ms in SQLAlchemy.
3. **Memory efficiency**: 99.3% L1 node reduction at extreme selectivity — critical for large-scale deployments where memory is the bottleneck.

### Where SQLAlchemy Wins

1. **Throughput**: 3.7x higher (45 vs 12 req/s). This is the single most important production metric, and it's limited by the single-threaded Jac runtime, not the index.
2. **Correctness**: Follow-then-read works (100% visibility). All Jac implementations fail (0%).
3. **Search composition**: Content filters reduce latency proportionally (161ms -> 16ms). Jac pays full traversal cost regardless.
4. **Write performance**: No warm-cache regression. Consistent 13-16ms writes.

### The Real Bottleneck Is Not the Index

All three Jac implementations (Naive, New, Filter Pushdown) share the same throughput ceiling (~12 req/s) and the same bugs (follow-then-read 0% visibility). The topology index — in any variant — only helps per-query latency for selective reads. The platform's production readiness is gated by:

1. **Single-threaded backend** (12 req/s cap)
2. **Cache invalidation correctness** (follow-then-read bug)
3. **Content filter architecture** (post-traversal filtering)

These are runtime/architectural issues, not index issues.
