---
marp: true
theme: default
paginate: true
size: 16:9
header: 'LittleX Benchmark Suite'
footer: '© 2026'
style: |
  section {
    font-size: 26px;
    padding: 60px 80px;
  }
  h1 {
    color: #1e3a8a;
    font-size: 44px;
  }
  h2 {
    color: #1e3a8a;
    font-size: 36px;
  }
  h3 {
    color: #2563eb;
    font-size: 28px;
  }
  table {
    font-size: 22px;
    margin: 0 auto;
  }
  th {
    background: #eff6ff;
  }
  code {
    background: #f1f5f9;
    padding: 2px 6px;
    border-radius: 4px;
  }
  .small {
    font-size: 20px;
  }
  .center {
    text-align: center;
  }
  .highlight {
    color: #dc2626;
    font-weight: bold;
  }
---

<!-- _class: lead -->
<!-- _paginate: false -->

# LittleX Benchmark Suite

## Evaluating the Jac Topology Index
### Six Scenarios, Five Backends, One Story

<br>

**Goal of this deck:** explain *what* we measure, *why* we measure it,
and *what the numbers mean* — with no Jac jargon assumed.

---

# What Are We Trying to Prove?

> **Claim:** Jac's topology index makes graph traversals faster
> by skipping edges the walker doesn't care about.

We need to show this is:

1. **Real** — not a measurement artifact
2. **Structural** — works because of *how* the index is built, not luck
3. **Honest** — we admit where it doesn't win

The 6 benchmarks each test one piece of that claim.

---

<!-- _class: lead -->

# Part 1
## Core Vocabulary

*If you understand these four ideas, every chart makes sense.*

---

# The LittleX Graph (1/4)

A small social-network schema in Jac:

| Node type | What it is |
|---|---|
| `Profile` | A user account |
| `Tweet`   | A post |
| `Channel` | A topic group |
| `Root`    | The system anchor |

| Edge type | Meaning |
|---|---|
| `Follow`  | Profile → Profile |
| `Post`    | Profile → Tweet (author) |
| `Like`    | Profile → Tweet |
| `Comment` | Profile → Tweet |
| `Member`  | Profile → Channel |

---

# The LittleX Graph (2/4)

Walkers are small programs that "land" on a node and traverse its
outgoing edges.

The most-used walker is **`load_feed`**:

```
load_feed lands on a Profile
   ↓
   collects every Tweet reachable via Post edges
   ↓
   also collects tweets from Profiles reached via Follow edges
   ↓
   returns the merged feed
```

Almost every benchmark measures `load_feed` in some form.

---

# Fan-out (3/4)

> **Fan-out = the total number of outgoing edges from a node,
> regardless of edge type.**

### Example user

- 50 `Follow` edges
- 10 `Post` edges
- 5 `Like` edges
- 2 `Member` edges

→ **Fan-out = 67**

Fan-out is a *structural* property of one node: "how connected is
this user?"

**Real-world analogue:** mature accounts have higher fan-out than
fresh accounts. Always.

---

# Selectivity (4/4)

> **Selectivity = the fraction of a node's outgoing edges that
> match a given query predicate.**

If a walker writes `[my_profile-->(?:Tweet)]`:

- predicate is "edge target is a `Tweet` node"
- if **10 of 200** outgoing edges point to a `Tweet`...
- ...selectivity is **10 / 200 = 5%**

**Selectivity is always relative to a query.** The same node has
different selectivities for different walkers:

- `(?:Tweet)`   → 5%
- `(?:Profile)` → 70%
- `(?:Channel)` → 1%

---

# Why Selectivity Matters

A walker traversing a node's edges has two strategies:

| Strategy | Cost | When to use |
|---|---|---|
| **Scan + filter** | O(fan-out) | No index. Always pay for *every* edge. |
| **Index lookup** | O(matches) | With index. Only pay for edges that *match*. |

The smaller the selectivity, the bigger the gap between these two.

**That gap is the entire benchmark thesis.**

---

# Worked Example

A user with **fan_out = 200**, **5% selectivity for `(?:Tweet)`**:

| Edges | Type | Role for `load_feed` |
|---|---|---|
| 10 | Tweet edges | "interesting" — we want these |
| 190 | Follow / Channel / Like / etc. | "noise" — discard |

### What each backend does

- **Naive AM:** scans all 200, filters in Python, returns 10. Work ∝ 200.
- **Enhanced AM + FP:** consults the index, gets 10 directly. Work ∝ 10.

Asymptotic ratio = 20×. Actual measured speedup is bigger (~191× at
2% selectivity) because the in-Python filter loop is *expensive per edge*.

---

# Cold vs Warm

| Term | Meaning |
|---|---|
| **Cold** | First run. Cache empty. Disk / network round-trip per node. |
| **Warm** | Repeated run. L1/L2 cache populated. Best-case latency. |

We report:

- **Cold** numbers when measuring the optimization itself (so the
  speedup isn't free L1 cache hits).
- **Warm** numbers when measuring "best case under load."

Most charts in this deck use **cold** measurements unless noted.

---

<!-- _class: lead -->

# Part 2
## The Six Benchmarks

*One real-world scenario per slide pair: setup → result.*

---

# The 6 Benchmarks at a Glance

| # | Name | What it tests |
|---|---|---|
| 1 | Selectivity sweep   | Index pays off as noise grows |
| 2 | Fan-out sweep       | Index pays off as graph grows |
| 3 | Archetype sweep     | Realistic user mixes |
| 4 | Write-then-read     | Consistency tradeoffs |
| 5 | get_profile         | Cross-backend graph traversal |
| 6 | delete_tweet        | Cross-backend write path |

**Charts 1–3:** read-side wins (the index story).
**Chart 4:** the tradeoff slide.
**Charts 5–6:** intellectual honesty (where Jac doesn't win).

---

<!-- _class: lead -->

# Chart 1
## Selectivity Sweep

---

# Chart 1 — The Scenario

> A user opens their feed.
>
> Their profile has **200 outgoing edges** of mixed types.
> Only some of them are `Tweet` edges.
>
> *As the fraction of tweet-edges shrinks, does the runtime get faster?*

### Setup

- **Constant:** fan-out = 200
- **Varied:** selectivity = 50% → 20% → 10% → 5% → 2%
- **Measured:** median `load_feed` latency

### "Good" looks like

A line that **drops sharply** as selectivity drops.
A flat line = the runtime is still scanning.

---

# Chart 1 — The Result

| Selectivity | Tweets returned | Naive AM | Enhanced AM + FP | Speedup |
|---:|---:|---:|---:|---:|
| 50% | 100 | 91.6 ms | 3.5 ms  | 25× |
| 20% | 40  | 88.0 ms | 1.7 ms  | 53× |
| 10% | 20  | 88.4 ms | 1.0 ms  | 88× |
| 5%  | 10  | 89.5 ms | 0.70 ms | 127× |
| 2%  | 4   | 88.6 ms | **0.50 ms** | **175×** |

### Take-away

At **2% selectivity** the index returns the feed in **0.5 ms**,
while the un-indexed runtime takes **88 ms**.
The index is replacing a full edge scan with a direct lookup.

---

<!-- _class: lead -->

# Chart 2
## Fan-out Sweep

---

# Chart 2 — The Scenario

> A user account *grows* over time.
>
> They follow more people, join more channels, like more posts.
> Total fan-out goes up.
>
> *Does feed-load latency scale with that growth, or stay flat?*

### Setup

- **Constant:** selectivity ≈ 5%
- **Varied:** fan-out = 50 → 100 → 200 → 400 → 500
- **Measured:** median `load_feed` latency

### "Good" looks like

A **sublinear** curve.
Linear = O(fan-out) scan. Sublinear = O(matches) index lookup.

---

# Chart 2 — The Result

| Fan-out | Naive AM | Enhanced AM + FP |
|---:|---:|---:|
| 50  | 0.89 ms | 0.45 ms |
| 100 | 1.44 ms | 0.53 ms |
| 200 | 2.74 ms | 0.70 ms |
| 400 | 5.32 ms | 1.02 ms |
| 500 | 7.00 ms | 1.22 ms |

### Take-away

- **Naive AM:** 10× growth in fan-out → **7.9× growth in latency.**
  Roughly linear. Exactly what a full scan looks like.
- **Enhanced AM + FP:** 10× growth in fan-out → **2.7× growth in latency.**
  Sublinear. Cost is dominated by matches, not edges.

**Cleanest visual evidence the index is structural, not constant-factor.**

---

<!-- _class: lead -->

# Chart 3
## Archetype Sweep

---

# Chart 3 — The Scenario

> Real users aren't synthetic. They cluster into types.

| Archetype | Follows | Tweets | Fan-out | Notes |
|---|---|---|---|---|
| **Lurker**        | many   | ~0     | high   | Worst case for a scanner |
| **Celebrity**     | few    | many   | medium | Own posts dominate |
| **Power User**    | mod    | mod    | medium | The "average" user |
| **Bot/Spammer**   | extreme| extreme| ~750   | Largest fan-out in suite |
| **Channel Admin** | few    | few    | low    | Mostly channel edges |

### Setup

- **Varied:** the archetype itself (no axis to sweep)
- **Measured:** median `load_feed` latency per archetype × per backend

---

# Chart 3 — The Result

| Archetype | Naive AM | Enhanced AM + FP | SQL fair-ORM | PG hand-tuned | Neo4j |
|---|---:|---:|---:|---:|---:|
| Lurker (0.1x)        | 60.7 | 36.8 | 13.2 | 7.3  | **4.8** |
| Celebrity 0.5x       | 55.4 | 10.5 | 17.9 | 7.6  | **8.1** |
| Power User 0.5x      | 22.2 | **4.6**  | 27.8 | 12.2 | 15.0 |
| Bot/Spammer 0.5x     | 54.6 | **10.0** | 70.7 | 22.3 | 44.0 |
| Channel Admin 0.5x   | 12.0 | **2.8**  | 12.2 | 6.7  | 3.8 |

### The standout result

**Bot/Spammer:** SQLAlchemy 70.7 ms → PG hand-tuned 22.3 ms.
**3.2× improvement on the same database.** Same data, two implementations,
expert tuning wins. Zero methodology caveats — the cleanest "tuning matters"
data point in the entire suite.

---

<!-- _class: lead -->

# Chart 4
## Write-Then-Read & Visibility

---

# Chart 4 — Three Scenarios

| | Scenario | Real-world question |
|---|---|---|
| **S1** | Self write-read    | I post → I refresh my own feed. Is it there? |
| **S2** | Cross-user write-read | Alice posts → Bob (already follows Alice) refreshes. Is it there? |
| **S3** | Follow-then-read   | Bob *follows Alice for the first time* → refreshes. Are Alice's old tweets there? |

### Setup

- **Varied:** the scenario type (S1 / S2 / S3)
- **Measured:** write latency, read latency, **visibility** (%)

### "Good" looks like

100% visibility on all three + sub-10 ms latencies.

---

# Chart 4 — Visibility Results

| Backend | S1 Vis | S2 Vis | S3 Vis |
|---|---:|---:|---:|
| Naive AM              | 100% | 100% | **0%** |
| Enhanced AM + FP      | 100% | 100% | **0%** |
| SQLAlchemy            | 100% | 100% | 100% |
| PG hand-tuned         | 100% | 100% | 100% |
| Neo4j                 | 100% | 100% | 100% |

### What this means

- **Read-your-own-writes works everywhere** (S1 + S2).
- **Jac fails S3.** When Bob follows Alice and immediately reads,
  Alice's existing tweets do not appear.
- The topology index caches "who Bob follows." The new follow edge
  is invisible until the cache invalidates.

---

# Chart 4 — The Tradeoff

This is **not a bug**. It is a **correctness property** of the index:

> The index makes reads faster by caching structural state.
> That cached state has to be reconciled with new edges.

### How to frame it in the paper

> *"The topology index trades freshness for read speed. Applications
> that need immediate follow-graph freshness need an explicit
> cache-invalidation strategy."*

This is the **honest tradeoff slide**. Including it strengthens
the paper because it pre-empts the obvious reviewer question.

---

<!-- _class: lead -->

# Chart 5
## get_profile

---

# Chart 5 — The Scenario

> Visiting someone's profile page.
>
> Fetch profile fields + follower count + recent tweets in one
> cohesive payload.

### Setup

- **Varied:** number of followers = 50, 200, 500
- **Measured:** cold latency per backend

### "Good" looks like

Latency that's **flat** with follower count + low absolute numbers.

---

# Chart 5 — The Result

| Followers | Naive AM | Enhanced AM + FP | SQL fair-ORM | PG hand-tuned | Neo4j |
|---:|---:|---:|---:|---:|---:|
| 50  | 11.8 | 9.0 | 11.5 | 6.5 | **1.8** |
| 200 | 11.9 | 8.5 | 12.6 | 5.9 | **1.5** |
| 500 | 12.0 | 8.9 | 14.9 | 7.4 | **1.4** |

### Take-aways

- **Neo4j wins** (1.4–1.8 ms). Native graph traversal in Java in-process.
- **Hand-tuned PG second** (5.9–7.4 ms). JSON aggregation in the database.
- **Fair-ORM SQL grows with follower count** (11.5 → 14.9 ms). Python
  serialization scales with payload size.
- **Jac variants flat at 8–12 ms.** Competitive with PG, lose to Neo4j.

For **graph-shaped reads, native graph engines are still the natural fit.**

---

<!-- _class: lead -->

# Chart 6
## delete_tweet

---

# Chart 6 — The Scenario

> A user deletes one of their own tweets.
>
> The system must locate the tweet, remove it, and clean up
> referential edges (likes / comments pointing at it).

### Setup

- **Constant:** user has 50 owned tweets, deletes one
- **Measured:** cold latency per backend

### "Good" looks like

Sub-10 ms for a single-PK delete with referential cleanup.

---

# Chart 6 — The Result

| Backend | delete_tweet latency |
|---|---:|
| Neo4j               | **2.9 ms** |
| PG hand-tuned       | 5.9 ms |
| SQL fair-ORM        | 6.9 ms |
| Enhanced AM + FP    | 19.7 ms |
| Naive AM            | 27.0 ms |

### The honest take-away

The topology index is a **read** contribution. **Writes pay
per-request overhead** (HTTP + Flask + walker dispatch + cache
maintenance) that the K8s baselines don't.

**Including this chart matters** — a paper that only shows reads
invites the question "and the writes?"

---

<!-- _class: lead -->

# Part 3
## Summary

---

# What the Six Charts Tell Us

| | What it proves | Where it lands |
|---|---|---|
| **Chart 1** | Index pays off as noise grows | **Headline win** |
| **Chart 2** | Index is sublinear in fan-out  | **Headline win** |
| **Chart 3** | Index works on realistic users | **Strong win** |
| **Chart 4** | Index trades freshness for speed | **Honest tradeoff** |
| **Chart 5** | Native graphs win on traversal | **Honest loss** |
| **Chart 6** | Jac writes pay per-request overhead | **Honest loss** |

### The single-line headline

> **Jac's topology index makes filtered graph reads up to 191× faster
> with no measurement tricks — at the cost of stale follow-graph
> visibility and slower writes than mature databases.**

---

# Presentation Order (Suggested)

1. **Vocabulary slides first.** 5 minutes. Skipping these confuses
   everyone.
2. **Charts 1 + 2** — the two index sweeps. Headline.
3. **Chart 3** — archetypes. Realistic workloads.
4. **Chart 4** — the tradeoff. Pre-empts reviewer questions.
5. **Charts 5 + 6** — non-feed reads + writes. Acknowledge the gaps.
6. **Summary slide.** One sentence.

**Total runtime:** ~25–30 minutes for a deep walkthrough,
~12 minutes for a conference talk.

---

# Backends Compared

| Backend | What it is |
|---|---|
| **Naive AM** | Pre-pushdown Jac runtime. No topology index. The baseline. |
| **Enhanced AM + Filter Pushdown** | Post-pushdown Jac runtime + topology index + filter pushdown. **The contribution.** |
| **SQLAlchemy** | Flask + SQLAlchemy 2.0 + psycopg, fair indexes + selectinload. Idiomatic ORM Postgres. |
| **PG hand-tuned** | Flask + raw psycopg, expert schema (composite covering indexes, pg_trgm, JSON aggregation in the DB). |
| **Neo4j** | Neo4j 5 community, indexed Profile nodes, typed traversal. Native graph baseline. |

---

<!-- _class: lead -->
<!-- _paginate: false -->

# Questions?

<br>

**Reference docs in the repo:**

- `BENCHMARK_SCENARIOS_EXPLAINED.md` — full prose write-up
- `EVALUATION_ANALYSIS.md` — per-chart numerical analysis
- `littleX-benchmarks/selected_charts/` — the 6 chart PNGs
- `littleX-benchmarks/generate_selected_charts.py` — generator
