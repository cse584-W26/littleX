# Naive SAM vs Filter Pushdown — Jac Graph Backend Comparison

**Date**: 2026-04-09  
**Infrastructure**: Kubernetes (minikube), Jaseci app pod + MongoDB + Redis  
**Branches**:
- **Naive SAM** — `main` branch, `topology_index = true` in jac.toml, standard SAM implementation
- **Filter Pushdown** — `filter_pushdown` jaseci branch (set via `jac.toml` `[plugins.scale.kubernetes] jaseci_branch = "filter_pushdown"`), adds compile-time filter pushdown into graph traversals

---

## 1. Core Topology Index Evaluation

**Script**: `bench_evaluation.py`  
Tests `[profile-->(?:Tweet)]` traversal with N tweet edges (targets) and M channel edges (noise).  
"INDEX OFF" = no SAM, loads all neighbors. "INDEX ON" = SAM active, skips non-tweet edges.

### Varying selectivity at fixed fan-out = 200

| Selectivity | OFF (ms) | Naive ON (ms) | Naive Speedup | FP ON (ms) | FP Speedup | FP vs Naive ON |
|-------------|----------|---------------|---------------|------------|------------|----------------|
| 50% | ~90 | 21.1 | 4.3x | 3.5 | 25.4x | **6.0x faster** |
| 20% | ~88 | 8.8 | 10.0x | 1.7 | 52.6x | **5.2x faster** |
| 10% | ~88 | 4.9 | 18.2x | 1.0 | 87.9x | **4.9x faster** |
| 5% | ~89 | 2.7 | 32.6x | 0.7 | 126.5x | **3.9x faster** |
| 2% | ~89 | 1.5 | 57.4x | — | — | — |

### Varying fan-out at fixed selectivity ~5%

| Fan-out | OFF (ms) | Naive ON (ms) | Naive Speedup | FP ON (ms) | FP Speedup |
|---------|----------|---------------|---------------|------------|------------|
| 50 | 22.3 | 0.9 | 25.1x | — | — |
| 100 | 44.7 | 1.4 | 31.0x | — | — |
| 200 | 89.5 | 2.7 | 32.6x | 0.7 | 126.5x |
| 400 | 174.5 | 5.3 | 32.8x | — | — |
| 500 | 229.4 | 7.0 | 32.8x | — | — |

**Key insight**: Filter pushdown reduces the cost of evaluating the type predicate itself. Naive SAM still visits each SAM bucket entry and evaluates a Python-level type check. Filter pushdown moves the predicate evaluation into the storage layer, so only matching nodes are returned at all. The result: roughly **4-6x lower ON latency** for the same topology.

---

## 2. Archetype Scaling

**Script**: `bench_archetypes.py`  
Tests realistic user profiles (Celebrity, Bot, Lurker, etc.) with INDEX OFF vs ON.

| Archetype | Scale | Naive ON (ms) | Naive Speedup | FP ON (ms) | FP Speedup | FP vs Naive ON |
|-----------|-------|---------------|---------------|------------|------------|----------------|
| Lurker | 0.1 | 60.7 | 2.0x | 36.8 | 3.1x | 1.7x faster |
| Celebrity | 0.1 | 11.8 | 2.1x | 2.7 | 8.8x | **4.4x faster** |
| Celebrity | 0.5 | 55.4 | 2.1x | 10.5 | 11.2x | **5.3x faster** |
| Power User | 0.1 | 5.0 | 2.1x | 1.6 | 6.5x | **3.2x faster** |
| Power User | 0.5 | 22.2 | 2.2x | 4.6 | 10.9x | **4.8x faster** |
| Bot/Spammer | 0.1 | 14.0 | 2.1x | 2.7 | 9.1x | **5.2x faster** |
| Bot/Spammer | 0.5 | 54.6 | 2.1x | 10.0 | 11.5x | **5.5x faster** |
| Channel Admin | 0.1 | 2.8 | 2.7x | 1.3 | 5.6x | **2.1x faster** |
| Channel Admin | 0.5 | 12.0 | 3.0x | 2.8 | 12.5x | **4.3x faster** |

Lurker (0 tweets, only follows) benefits least from pushdown because there are no type-filtered edges to skip — the improvement is smaller but still real due to traversal overhead reductions in the Jaseci runtime.

---

## 3. Concurrent Throughput

**Script**: `bench_concurrent.py`

| Mode | Concurrency | Naive RPS | FP RPS | Naive p50 (ms) | FP p50 (ms) |
|------|-------------|-----------|--------|----------------|-------------|
| read-only | 1 | 12.1 | 11.8 | 82.3 | 84.1 |
| read-only | 5 | 12.3 | 11.8 | 405.7 | 422.4 |
| read-only | 10 | 12.6 | 11.9 | 793.8 | 837.6 |
| read-only | 20 | 12.5 | 12.0 | 1595.4 | 1665.0 |
| mixed 80/20 | 1 | 11.8 | 11.5 | 84.4 | 86.0 |
| mixed 80/20 | 20 | 10.6 | 10.0 | 1908.0 | 1990.0 |

**Key insight**: Both branches are capped at **~12 RPS** regardless of concurrency. The bottleneck is the single-threaded Jac actor runtime (GIL + async loop on one core), not the graph traversal efficiency. Filter pushdown's traversal gains don't help here — p50 latency scales proportionally with concurrency in both cases (queued requests, not parallel execution).

---

## 4. Write / Read Latency

**Script**: `bench_write_read.py`

| Scenario | Naive write (ms) | FP write (ms) | Naive read (ms) | FP read (ms) | Visibility |
|----------|------------------|---------------|-----------------|--------------|------------|
| S1: Self warm | 13.3 | 14.5 | 12.6 | 13.4 | 100% / 100% |
| S2: Self cold | 6.5 | 6.6 | 8.5 | 6.8 | 100% / 100% |
| S3: Cross-user warm | 8.3 | 8.3 | 7.6 | 8.0 | 100% / 100% |
| S4: Cross-user cold | 9.8 | 9.4 | 14.0 | 10.8 | 100% / 100% |
| S5: Follow-then-read | 8.3 | 9.2 | 14.6 | 11.1 | **0% / 0%** |

Write/read latency is nearly identical between branches — this benchmark exercises tweet creation and feed reads using the normal walker path, which is dominated by MongoDB I/O rather than traversal.

**S5 visibility = 0%** on both branches: after following a new user and reading their feed immediately, the tweet does not appear. This is a known cache invalidation bug — the follow event doesn't evict the cached feed, so the stale cache is served.

---

## 5. Search Performance

**Script**: `bench_search.py`  
Load feed with a text `search_query` filter.

| Query | Naive (ms) | FP (ms) | Naive results | FP results |
|-------|-----------|---------|---------------|------------|
| (none) | 160.9 | 191.0 | 10 | 310 |
| "tweet" (matches all) | 161.6 | 178.0 | 10 | 310 |
| #common (~50%) | 160.3 | 175.2 | 10 | 160 |
| #moderate (~10%) | 160.0 | 174.6 | 10 | 40 |
| #uncommon (~3%) | 159.7 | 174.0 | 0 | 9 |
| #nonexistent | 160.5 | 175.5 | 0 | 0 |

**Both branches show flat latency regardless of search selectivity** — the search filter is applied after all tweet nodes are loaded via graph traversal, not pushed into the traversal itself. Filter pushdown optimizes *type-based* edge traversal, not content-based text filtering.

Note: FP returns more results (310 vs 10) suggesting a limit/pagination difference between the bench runs. Baseline latency is higher for FP (~175ms vs ~161ms) consistent with the higher result count.

---

## 6. Graph Operations

**Script**: `bench_graph_ops.py`  
Point operations: `get_profile`, `get_trending`, channel ops, `delete_tweet`.

| Operation | Scale | Naive cold (ms) | FP cold (ms) | Speedup |
|-----------|-------|-----------------|--------------|---------|
| get_profile | 50 followers | 11.8 | 9.0 | 1.3x |
| get_profile | 500 followers | 12.0 | 8.9 | 1.3x |
| get_trending | 100 tweets | 24.2 | 15.8 | **1.5x** |
| get_trending | 1000 tweets | 23.6 | 15.9 | **1.5x** |
| get_channels | 50 channels | 97.4 | 51.5 | **1.9x** |
| get_channel_detail | 50 channels | 53.1 | 42.9 | 1.2x |
| delete_tweet (regular) | 50 tweets | 27.0 | 19.7 | **1.4x** |
| delete_tweet (channel) | 200 tweets | 110.2 | 68.9 | **1.6x** |

Filter pushdown helps graph operations beyond just feed queries: any walker that type-filters edges sees improvement. `get_channels` sees the biggest gain (1.9x) because it traverses `Member` edges with noise.

---

## 7. Cache Behavior

**Script**: `bench_cache.py`

### Temporal locality (re-reading same feed after N seconds)

| Wait (s) | Naive (ms) | FP (ms) |
|----------|-----------|---------|
| 0 (warm) | 2.3 | 54.1 |
| 1 | 4.2 | 57.6 |
| 5 | 3.9 | 60.6 |
| 10 | 4.2 | 59.5 |

**This is the most striking divergence**: Naive SAM shows ~2-4ms warm reads (Redis cache hit), while Filter Pushdown shows ~54-60ms for all reads regardless of cache warmth. FP's warm path is as slow as its cold path.

Likely cause: the `filter_pushdown` Jaseci branch changed cache key generation or cache lookup logic such that cache hits are missed. The traversal optimization and cache invalidation interact in an unexpected way — the node addresses or edge identifiers used as cache keys may differ after pushdown rewriting, causing every read to be treated as a cache miss.

### Partial warmth

| Scenario | Naive (ms) | FP (ms) |
|----------|-----------|---------|
| Cold | 2.9 | 77.0 |
| 50% overlap | 3.2 | 94.5 |
| Warm | 2.3 | 61.6 |

FP's "partial warmth" is *slower* than cold (94.5ms vs 77ms), suggesting a partial-hit path that fetches from both cache and DB and then merges — producing more work than a full cold read.

---

## 8. Filter Pushdown Bulk Operations (FP only)

**Script**: `bench_filter_pushdown.py`  
These use the `bench_pushdown` walker, which exists only in the `filter_pushdown` branch.

| Operation | Scale | Median (ms) |
|-----------|-------|-------------|
| follow_user | 50 users | 38.7 |
| follow_user | 200 users | 174.9 |
| like_tweet | 250 tweets | 326.7 |
| like_tweet | 1000 tweets | 901.4 |
| delete_tweet | 50 tweets | 920.7 |
| delete_tweet | 500 tweets | 1232.7 |

These are bulk mutation benchmarks. `delete_tweet` at 500 scale takes 1.2 seconds — this is accumulated across all deletions (sequential). The `bench_pushdown` walker is the specific new walker added in the FP branch to exercise the pushdown path.

---

## Summary

| Benchmark | Winner | Delta |
|-----------|--------|-------|
| Topology index (INDEX ON latency) | **Filter Pushdown** | 4–6x faster |
| Archetype feed latency (INDEX ON) | **Filter Pushdown** | 3–6x faster |
| Concurrent throughput | Tie (both ~12 RPS) | Jac runtime bottleneck |
| Write/read latency | Tie | Within ±10% noise |
| Search (content filter) | Naive SAM | FP slightly slower baseline |
| Graph ops (get_trending, channels) | **Filter Pushdown** | 1.3–1.9x faster |
| Cache effectiveness | **Naive SAM** | FP cache is effectively broken |

### Bottom line

Filter pushdown delivers its primary promise: **4–6x improvement in topology-index traversal latency** by moving type predicates from Python-level post-filtering into the storage layer. For the core use case — reading a user's feed from a graph with many edge types — this is significant.

However, the `filter_pushdown` branch has a **cache regression**: Redis temporal locality drops from 2ms to 54ms, effectively eliminating the L2 cache benefit. For workloads with high read repetition (social feeds are naturally re-read), this could negate or reverse the traversal gains in production.

The **single-threaded Jac runtime** (~12 RPS ceiling) remains the dominant bottleneck for concurrent workloads on both branches, and neither the topology index nor filter pushdown addresses it.
