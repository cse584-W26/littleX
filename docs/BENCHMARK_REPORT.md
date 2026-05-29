# LittleX Benchmark Report

## Overview

This report covers **7 benchmarks** run across **3 implementations** of the LittleX social graph backend:

| Implementation | Description | Index? |
|----------------|-------------|--------|
| **Naive SAM** | Original topology index (binary blob, O(edges) scan) | Yes |
| **New SAM** | Optimized topology index (dict-based, O(1) lookup) | Yes |
| **SQLAlchemy** | Traditional relational backend (no graph index) | No |

All Jac benchmarks ran on Kubernetes (minikube) with MongoDB + Redis (200MB LRU). SQLAlchemy used a relational DB backend.

---

## Why These Benchmarks? Real-World Mapping

Each benchmark targets a specific real-world usage pattern that a social platform like X/Twitter must handle:

### 1. Core Topology Index Evaluation
**Real-world scenario**: A user opens their feed. The system must traverse `Profile -> Follow -> Profile -> Tweet` edges, but most edges are *noise* (channels, likes, etc.). The topology index skips irrelevant edges.

**Why it matters**: This is the single most common operation on any social platform --- the home feed load. Optimizing it has the highest impact on user-perceived performance. The selectivity/fan-out sweep reveals exactly when the index pays off and when it doesn't.

### 2. User Archetype Sweep
**Real-world scenario**: Not all users are the same. A **Lurker** (follows 500, posts 0) creates maximum noise for the index. A **Celebrity** (follows 20, posts 5000) has high selectivity. A **Bot** (follows 10K) stresses extreme fan-out. A **Channel Admin** (50 channels) introduces 3 edge types.

**Why it matters**: If the index only helps one user type, it's not worth the complexity. This benchmark proves the optimization generalizes across all real usage patterns.

### 3. Concurrent Load Test
**Real-world scenario**: Thousands of users hit the platform simultaneously --- reading feeds, posting tweets, liking content. This tests throughput under parallel load.

**Why it matters**: Single-user benchmarks can be misleading. A system that's fast for one user might collapse under contention. This reveals the true throughput ceiling and whether the index helps under load.

### 4. Write-Then-Read Latency
**Real-world scenario**: A user posts a tweet and expects to see it in their feed *immediately*. A user follows someone new and expects their tweets to appear. This tests write propagation and cache invalidation.

**Why it matters**: Write visibility is critical for user trust. If a user posts something and it doesn't appear, they'll post it again (creating duplicates) or think the platform is broken. The follow-then-read scenario tests a particularly tricky cache invalidation path.

### 5. Graph Operations Beyond Feed
**Real-world scenario**: Users don't just read feeds. They view profiles (get_profile), check trending topics (get_trending), browse channels (get_channels), and delete tweets (delete_tweet). Each has a different traversal pattern.

**Why it matters**: Optimizing only `load_feed` would leave other critical paths slow. This benchmark ensures the system performs well across all user-facing operations.

### 6. Search Query Selectivity
**Real-world scenario**: A user searches for "#breaking" in their feed. The system must combine graph traversal (find tweets from followed users) with content filtering (match the search term).

**Why it matters**: Tests whether the topology index and content filters *compose* --- i.e., whether using both together is faster than using either alone. On real Twitter, search is one of the heaviest operations.

### 7. Cache Behavior
**Real-world scenario**: User A loads their feed (warming the cache), then User B (who follows many of the same people) loads theirs. Also: a user loads their feed, goes idle for 10 seconds, then refreshes.

**Why it matters**: Real cache states are never fully warm or fully cold --- they're somewhere in between. This tests whether the system efficiently shares cached data across users and how quickly cache benefits decay.

---

## Benchmark Results Summary

### Benchmark 1: Core Topology Index (Feed Load)

Best-case speedups for indexed feed queries:

| Configuration | Naive SAM | New SAM | Improvement |
|---------------|-----------|---------|-------------|
| 200 fan-out, 50% selectivity | 4.3x | **26.2x** | 6.1x |
| 200 fan-out, 10% selectivity | 18.2x | **86.9x** | 4.8x |
| 200 fan-out, 2% selectivity | 57.4x | **190.6x** | 3.3x |
| 500 fan-out, 1% selectivity | 89.8x | **439.8x** | 4.9x |

**L1 Memory Reduction** (nodes loaded):

| Selectivity | Without Index | With Index | Reduction |
|-------------|--------------|------------|-----------|
| 50% | 403 nodes | 102 nodes | 75% |
| 10% | 403 nodes | 22 nodes | 95% |
| 5% | 403 nodes | 12 nodes | 97% |
| 1% | 1003 nodes | 7 nodes | **99.3%** |

SQLAlchemy (no index) scales linearly: 92ms at fan-out=50 to **1010ms at fan-out=500**.

---

### Benchmark 2: User Archetypes

| Archetype | Scale | Naive SAM Speedup | New SAM Speedup | SQLAlchemy (ms) |
|-----------|-------|-------------------|-----------------|-----------------|
| Lurker | 0.1x | 2.0x | 3.3x | 92ms |
| Lurker | 0.5x | 1.1x | 1.1x | 436ms |
| Celebrity | 0.1x | 2.1x | **9.5x** | 93ms |
| Celebrity | 0.5x | 2.1x | **12.2x** | 197ms |
| Power User | 0.1x | 2.1x | **6.9x** | 130ms |
| Power User | 0.5x | 2.2x | **11.4x** | 376ms |
| Bot/Spammer | 0.1x | 2.1x | **8.9x** | 297ms |
| Bot/Spammer | 0.5x | 2.1x | **11.0x** | 1105ms |
| Channel Admin | 0.1x | 2.7x | **6.3x** | 247ms |
| Channel Admin | 0.5x | 3.0x | **13.1x** | 291ms |

**Key finding**: New SAM speedup *compounds at larger scales* (3x at 0.1x -> 13x at 0.5x), while Naive SAM stays flat (~2x). SQLAlchemy latency scales linearly with edge count, reaching **1.1 seconds** for the Bot archetype at 0.5x.

---

### Benchmark 3: Concurrent Load

| Metric | Jac (Naive/New SAM) | SQLAlchemy |
|--------|-------------------|------------|
| Throughput (1 user) | 12 req/s | **44 req/s** |
| Throughput (20 users) | 12 req/s | **45 req/s** |
| p50 latency (1 user) | 82ms | **23ms** |
| p50 latency (20 users) | 1595ms | **443ms** |
| Throughput scaling | Flat (single-threaded) | Flat (but 3.7x higher) |

**Key finding**: SQLAlchemy delivers **3.7x higher throughput** than both Jac implementations. The Jac backend is single-threaded, capping at ~12 req/s regardless of concurrency. This is the most critical bottleneck for production readiness.

---

### Benchmark 4: Write-Then-Read Visibility

| Scenario | Naive SAM | New SAM | SQLAlchemy |
|----------|-----------|---------|------------|
| Self write-read (warm) | 13ms write, 13ms read, **100%** | 107ms write, 105ms read, **100%** | 15ms write, 13ms read, **100%** |
| Self write-read (cold) | 7ms write, 9ms read, **100%** | 6ms write, 7ms read, **100%** | --- | 
| Cross-user (warm) | 8ms, 8ms, **100%** | 9ms, 8ms, **100%** | 15ms, 16ms, **100%** |
| Cross-user (cold) | 10ms, 14ms, **100%** | 9ms, 10ms, **100%** | --- |
| Follow-then-read | 8ms, 15ms, **0%** | 8ms, 11ms, **0%** | 16ms, 24ms, **100%** |

**Key finding**: Both Jac implementations have a **follow-then-read visibility bug** --- after following a new user, their tweets don't appear in the feed (0% visibility). SQLAlchemy handles this correctly (100%). The New SAM also has a **warm-cache write penalty** (107ms vs 13ms) due to maintaining the richer index structure during writes.

---

### Benchmark 5: Graph Operations

| Operation | Naive SAM (cold) | New SAM (cold) | SQLAlchemy | Winner |
|-----------|-----------------|----------------|------------|--------|
| get_profile (50 followers) | 12ms | **8.5ms** | 25ms | New SAM |
| get_profile (500 followers) | 12ms | **8.3ms** | 175ms | New SAM |
| get_trending (1000 tweets) | 24ms | **16ms** | --- | New SAM |
| get_channels (50 channels) | 97ms | **50ms** | --- | New SAM |
| delete_tweet (regular) | 27ms | **17ms** | 167ms | New SAM |
| delete_tweet (channel) | 110ms | **66ms** | --- | New SAM |

**Key finding**: New SAM is **25-53% faster** across all graph operations due to bulk memory access (`bulk_get()`) and vectorized DB queries, even for operations that don't use the topology index. SQLAlchemy's `get_profile` scales linearly with followers (25ms -> 175ms) while both SAM implementations stay flat (~8-12ms).

---

### Benchmark 6: Search

| Query | Jac (both SAMs) | SQLAlchemy |
|-------|-----------------|------------|
| No filter | 161ms | 161ms |
| #common (~50%) | 160ms | **95ms** |
| #moderate (~10%) | 160ms | **42ms** |
| #rare (~0.5%) | 160ms | **17ms** |
| #nonexistent | 161ms | **16ms** |

**Key finding**: In Jac, search latency is **flat at ~160ms** regardless of selectivity --- the content filter is applied *after* full graph traversal. SQLAlchemy pushes filtering into the query, reducing latency proportionally with selectivity (161ms -> 16ms). This is a major architectural gap.

---

### Benchmark 7: Cache Behavior

**Partial cache warmth (50% follow overlap):**
- Naive SAM: Cold 2.9ms, Partial 3.2ms, Warm 2.3ms --- **no shared cache benefit**
- New SAM: Cold 75ms, Partial 87ms, Warm 52ms --- **no shared cache benefit**

**Temporal locality:**
- Both implementations: slight degradation after 1s idle, then stable through 10s
- No progressive cache decay observed

**Key finding**: The L1 cache appears to be user-scoped --- User A warming the cache does not help User B, even with 50% follow overlap. This limits cache efficiency in multi-user scenarios.

---

## Cross-Implementation Comparison

| Dimension | Naive SAM | New SAM | SQLAlchemy |
|-----------|-----------|---------|------------|
| Feed speedup (best) | 89.8x | **439.8x** | 1x (no index) |
| Feed latency (typical) | 89ms | 89ms (OFF), **0.7ms** (ON) | 92-1010ms |
| Throughput | 12 req/s | 12 req/s | **45 req/s** |
| Follow-then-read | Bug (0%) | Bug (0%) | **Works (100%)** |
| Search composition | No | No | **Yes** |
| Profile scaling | Flat O(1) | Flat O(1) | Linear O(n) |
| Write latency (warm) | 13ms | **107ms** (regression) | 15ms |
| Graph ops speed | Baseline | **25-53% faster** | Slower |

---

## Critical Bottlenecks & Recommendations

### 1. Single-Threaded Backend (CRITICAL)
- **Impact**: Caps throughput at ~12 req/s regardless of optimizations
- **Evidence**: Concurrent benchmark shows flat throughput across 1-20 users
- **SQLAlchemy comparison**: 3.7x higher throughput (45 req/s) with the same test
- **Recommendation**: Enable async processing or horizontal pod scaling

### 2. Follow-Then-Read Visibility Bug (HIGH)
- **Impact**: After following a new user, their tweets don't appear in the feed
- **Evidence**: 0% visibility in both Jac implementations; SQLAlchemy works correctly
- **Recommendation**: Investigate cache invalidation on new Follow edge creation

### 3. Search Filter Not Composed with Index (MEDIUM)
- **Impact**: Search queries don't reduce the number of nodes loaded
- **Evidence**: Flat ~160ms regardless of search term; SQLAlchemy scales down to 16ms
- **Recommendation**: Push content filters into the topology index or use DB-level filtering

### 4. O(n^2) get_channels (MEDIUM)
- **Impact**: Channel listing is 97ms at 50 channels (Naive), 50ms (New SAM)
- **Evidence**: Nested member-counting loop scales quadratically
- **Recommendation**: Pre-compute member counts or use a counter cache

### 5. Warm-Cache Write Regression in New SAM (LOW)
- **Impact**: 107ms vs 13ms for warm-cache self-write-read
- **Evidence**: MRO fan-out maintenance cost during writes
- **Recommendation**: Defer index updates or batch them asynchronously

### 6. No Shared Cache Benefit (LOW)
- **Impact**: User A's cached data doesn't help User B's feed load
- **Evidence**: Partial warmth test shows no improvement (actually slightly slower)
- **Recommendation**: Consider a shared L2 cache layer or content-addressed caching

---

## Conclusion

The **New SAM topology index** delivers dramatic improvements for read-heavy, selective queries (up to **440x speedup**), making it the clear winner for feed-load performance. However, the platform's production readiness is limited by the **single-threaded throughput bottleneck** (12 req/s vs SQLAlchemy's 45 req/s), a **follow-then-read visibility bug**, and the inability to **compose search filters with the index**.

The SQLAlchemy baseline, while lacking a topology index, handles concurrency better, has working write propagation, and composes search filters efficiently --- highlighting areas where the Jac backend needs architectural improvements beyond index optimization.
