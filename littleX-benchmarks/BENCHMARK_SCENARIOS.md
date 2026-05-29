# Real-World Benchmark Scenarios for LittleX

Benchmark scenarios modeled after real X/Twitter usage patterns, designed to stress-test the topology index and graph query performance beyond the current selectivity/fan-out evaluation.

## Current Coverage

Seven benchmarks have been implemented and run across three implementations (Naive SAM, New SAM, SQLAlchemy):

| # | Benchmark | Script | Status | Key Finding |
|---|-----------|--------|--------|-------------|
| 1 | Core Topology Index Eval | `bench_evaluation.py` | DONE | New SAM: up to 440x speedup |
| 2 | User Archetype Sweep | `bench_archetypes.py` | DONE | 3-13x speedup across all archetypes |
| 3 | Concurrent Load Test | `bench_concurrent.py` | DONE | Throughput capped at ~12 req/s (single-threaded) |
| 4 | Write-Then-Read Latency | `bench_write_read.py` | DONE | Follow-then-read visibility bug (0%) |
| 5 | Graph Ops Beyond Feed | `bench_graph_ops.py` | DONE | New SAM 25-53% faster across all ops |
| 6 | Search Query Selectivity | `bench_search.py` | DONE | Content filter doesn't compose with index (~160ms flat) |
| 7 | Cache Behavior | `bench_cache.py` | DONE | No shared cache benefit across users |
| 8 | Feed Depth / Multi-Hop | — | NOT IMPLEMENTED | Requires new walkers |
| 9 | Data Scale Progression | — | NOT IMPLEMENTED | Requires large data generation |
| 10 | Pushdown INDEX ON/OFF | `bench_pushdown_index.py` | READY TO RUN | Isolates filter pushdown value with INDEX toggle |

Results are stored under `Naive_SAM/`, `New_SAM/`, and `../littleX_sqlalchemy_jac/benchmarks/SQLAlchemy_results/`. See `BENCHMARK_REPORT.md` in the repo root for the full cross-implementation comparison.

---

## 1. User Archetype Benchmark — DONE

Real users have vastly different graph shapes. Each creates different index pressure.

| Archetype | Following | Followers | Tweets | Channels | Real Example |
|-----------|-----------|-----------|--------|----------|--------------|
| Lurker | 500+ | 5 | 0 | 0 | Reads feed, never posts |
| Celebrity | 20 | 100,000+ | 5,000 | 0 | High-profile accounts |
| Power User | 300 | 300 | 2,000 | 10 | Active community member |
| Bot/Spammer | 10,000 | 50 | 50,000 | 0 | Mass-follow, mass-tweet |
| Channel Admin | 50 | 50 | 100 | 50 | Runs many channels |

**What was measured:**
- `load_feed` latency for each archetype (cold-start only, INDEX OFF vs INDEX ON)
- L1 nodes loaded per query per archetype
- Index speedup per archetype
- Two scale factors: 0.1x and 0.5x

**Key results:**
- Naive SAM: consistent ~2x speedup across all archetypes
- New SAM: **3.3x to 13.1x** speedup, compounding at larger scales
- Channel Admin benefits most (3 edge types = more noise to skip)
- SQLAlchemy: 92ms–1105ms (scales linearly with edge count, no index)

**What was NOT measured (vs original plan):**
- `get_profile` latency per archetype (tested separately in Benchmark 5)
- Follower count impact on archetypes (only followee-side tested)
- Scale factors beyond 0.5x (1.0x not tested due to time/resource constraints)

---

## 2. Concurrent Users / Contention — DONE

Current benchmarks are single-threaded. Real X serves thousands of concurrent requests.

**Scenarios tested:**
- 1, 5, 10, 20 concurrent users loading feeds simultaneously
- Two modes: read-only and mixed (80% read / 20% write)
- 20 users created, 50 total requests per concurrency level

**Key results:**
- Jac (both SAMs): **throughput flat at ~12 req/s** regardless of concurrency — single-threaded backend
- Latency scales linearly with concurrency (p50: 82ms at 1 user -> 1595ms at 20 users)
- Mixed workload reduces throughput by ~15%
- SQLAlchemy: **45 req/s** (3.7x higher), same scaling pattern
- Index optimization does NOT help throughput — bottleneck is elsewhere

**What was NOT tested (vs original plan):**
- 50, 100 concurrent users (limited to 20)
- Write contention on same resource (e.g., multiple users liking same tweet)
- Cache contention (concurrent cache clears vs reads)
- `locust`-based load generation (used Python `threading` instead)

---

## 3. Write-Then-Read Latency — DONE

How quickly does a new tweet appear in a feed after posting?

**Scenarios tested:**

| Scenario | Description | Cache state |
|----------|-------------|-------------|
| **S1**: Self write-read (warm) | User posts tweet, loads own feed | Warm cache |
| **S2**: Self write-read (cold) | User posts tweet, cache cleared, loads own feed | Cold start |
| **S3**: Cross-user write-read (warm) | User A posts, User B (follower) loads feed | Warm cache |
| **S4**: Cross-user write-read (cold) | User A posts, cache cleared, User B loads feed | Cold start |
| **S5**: Follow-then-read | User follows new person, cache cleared, loads feed | Cold start |

**Key results:**
- 100% visibility for all tweet-write scenarios (S1-S4) in both Jac and SQLAlchemy
- **Follow-then-read (S5): 0% visibility in both Jac implementations** — cache invalidation bug
- SQLAlchemy: **100% visibility for follow-then-read** — works correctly
- New SAM regression: warm-cache write latency jumped to **107ms** (vs 13ms Naive) due to MRO fan-out maintenance cost

**What was NOT tested (vs original plan):**
- Whether topology index needs rebuilding after writes (partially answered — S5 suggests it does)
- Quantified cache invalidation overhead

---

## 4. Graph Operations Beyond Feed — DONE

Other walkers are completely unbenchmarked. ~~(Now benchmarked.)~~

### 4a. `get_profile` — Celebrity Profile

- Tested with 50, 200, 500 followers (inbound Follow edges)
- **Jac result**: Flat ~8-12ms cold regardless of follower count — efficient inbound traversal
- **SQLAlchemy result**: Scales linearly (25ms at 50 -> **175ms at 500** followers)
- New SAM ~31% faster than Naive SAM on cold starts

### 4b. `get_trending` — Full Graph Scan

- Tested with 100, 500, 1000 tweets with hashtags
- **Result**: Flat ~16-24ms cold regardless of tweet count — dominated by profile iteration overhead, not tweet scanning
- No selectivity benefit (expected — full scan by design)

### 4c. `get_channels` + `get_channel_detail`

- Tested with 10 and 50 channels (5 posts each)
- **Result**: O(n^2) scaling — 17ms at 10 channels, **97ms at 50 channels** (Naive), **50ms** (New SAM)
- Nested member-counting loop is the bottleneck
- New SAM 48-53% faster due to bulk memory access compounding across nested loops

### 4d. `delete_tweet` — Needle in a Haystack

- Tested regular tweets vs tweets in channels (20 channels x 10 tweets)
- **Result**: Channel deletion is **4x slower** (110ms Naive / 66ms New SAM vs 27ms/17ms regular)
- Must search across all channels to find the tweet

**What was NOT tested (vs original plan):**
- `get_profile` at 1K, 5K, 10K, 50K followers (limited to 500)
- `get_channels` at 100, 500, 1000 channels (limited to 50)
- `get_channel_detail` for channels with 100, 1K, 10K posts (only 5 posts per channel)
- INDEX ON vs OFF comparison for graph ops (only measured absolute latency)

---

## 5. Feed Depth / Multi-Hop Traversals — NOT IMPLEMENTED

Current `load_feed` does 2 hops: `Profile -> Follow -> Profile -> Tweet`. Real X has deeper traversals.

**Proposed scenarios:**
- **Retweets/Reposts** (3-hop): `Me -> Follow -> User -> Repost -> OriginalTweet`
- **Suggested users** (3-hop): `Me -> Follow -> User -> Follow -> User` (followers of followers)
- **Channel feeds** (3-hop): `Me -> Member -> Channel -> ChannelPost -> Tweet`

**What to measure:**
- Latency scaling per additional hop
- Node explosion factor (how many nodes loaded at each depth)
- Index benefit at each hop depth

**Why not implemented:** Requires new walkers or extending existing ones. High effort relative to other benchmarks.

---

## 6. Search Query Selectivity — DONE

`load_feed` accepts a `search_query` parameter that filters by content substring. This adds a second selectivity dimension on top of the topology index.

**Scenarios tested:**
- No filter (baseline), "tweet" (~100%), #common (~50%), #moderate (~10%), #uncommon (~3%), #rare (~0.5%), #nonexistent (0%)
- 300 tweets across 30 followed users, 5 warm runs per query

**Key results:**
- **Jac (both SAMs): Latency flat at ~160ms** regardless of search term
- Content filtering applied **after** full graph traversal — does not reduce nodes loaded
- **SQLAlchemy: Latency scales with selectivity** (161ms baseline -> **16ms** for nonexistent term)
- SQLAlchemy pushes filtering into the DB query, composing it with data retrieval

**Implication:** The topology index and content filters do NOT compose in Jac. The index reduces type-based noise, but search queries still pay full traversal cost. This is a significant architectural gap compared to the relational approach.

---

## 7. Cache Behavior Under Pressure — PARTIALLY DONE

### 7a. Partial Cache Warmth — DONE

- User A follows 40 users (20 shared + 20 unique). User B follows 40 users (20 shared + 20 different unique). 50% overlap.
- User A loads feed (warms cache). Then User B loads feed.
- **Result: No shared cache benefit.** Partial warmth was actually *slower* than cold start in both implementations.
- Cache appears to be user-scoped — User A's warm data doesn't help User B's traversal path.

### 7b. Cache Eviction Under Memory Pressure — NOT DONE

- Redis configured with `maxmemory=200mb` and LRU eviction
- **Not tested**: Loading enough data to exceed cache capacity and measuring degradation
- Would reveal the knee point where cache stops being effective

### 7c. Temporal Locality — DONE

- User loads feed, waits 0/1/5/10 seconds, loads again
- **Result**: Slight degradation after 1s idle (2.3ms -> 4.2ms), then stable through 10s
- No progressive cache decay — the initial jump is likely connection pool / TCP keepalive effects, not actual cache eviction

---

## 8. Data Scale — NOT IMPLEMENTED

Current benchmarks use small data (max 500 edges per user, ~100 imported users).

| Scale | Users | Tweets | Follows | What It Tests |
|-------|-------|--------|---------|---------------|
| Small | 100 | 1K | 500 | Current benchmarks (done) |
| Medium | 5K | 50K | 25K | Full dataset (available but not used for scale testing) |
| Large | 50K | 500K | 250K | Memory pressure, cache eviction |
| Stress | 500K | 5M | 2.5M | System limits, MongoDB/Redis saturation |

**What to measure at each scale:**
- `load_feed` latency (cold + warm)
- `get_trending` latency (full scan)
- Memory usage (Redis, MongoDB, pod RSS)
- Index build/rebuild time
- Query planner overhead

**Why not implemented:** Requires large synthetic data generation and extended runtimes. High effort but would reveal critical system limits.

---

## Implementation Priority (Updated)

| Priority | Scenario | Status | Expected Insight |
|----------|----------|--------|------------------|
| ~~1~~ | ~~User Archetype Benchmark~~ | **DONE** | Different graph shapes reveal index strengths/weaknesses |
| ~~2~~ | ~~Concurrent Load Test~~ | **DONE** | Single-threaded bottleneck identified (12 req/s) |
| ~~3~~ | ~~Write-Then-Read Latency~~ | **DONE** | Follow-then-read visibility bug found |
| ~~4~~ | ~~Graph Ops Beyond Feed~~ | **DONE** | O(n^2) get_channels, 4x slower channel deletion |
| ~~5~~ | ~~Search Query Selectivity~~ | **DONE** | Content filter doesn't compose with index |
| ~~6~~ | ~~Cache Behavior~~ | **PARTIAL** | No shared cache benefit; eviction test still needed |
| 7 | Cache Eviction Under Pressure | TODO | Find the cache capacity knee point |
| 8 | Multi-Hop Traversals | TODO | Requires new walkers; tests node explosion at depth |
| 9 | Data Scale Progression | TODO | Reveals system limits at 50K-500K users |

---

## SQLAlchemy Baseline — Additional Benchmarks

The SQLAlchemy implementation was also benchmarked with two additional tests not present in the Jac suite:

### Filter Pushdown Operations
- `follow_user`: 20ms at 50 users, 60ms at 200 users (linear scaling)
- `like_tweet`: 75ms at 250 tweets, 113ms at 1000 tweets
- `delete_tweet`: Constant ~113ms regardless of tweet count (50-500)

### Eval (Fan-out without Index)
- Latency scales linearly: **92ms** (fan-out=50) to **1010ms** (fan-out=500)
- Confirms the value of the topology index — without it, every additional follow doubles the cost
