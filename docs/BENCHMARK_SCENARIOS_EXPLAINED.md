# LittleX Benchmark Scenarios — Detailed Explanation

> A complete walkthrough of the six selected benchmark scenarios, written
> for an audience that has not seen the LittleX schema or the topology
> index before. Covers the core vocabulary (fan-out, selectivity, cold
> vs warm), the real-world meaning of each benchmark, what's varied,
> what's measured, and what "good" looks like.

---

## Part 1 — Core Vocabulary

These four terms come up everywhere; pin them down once and you can
explain every chart cleanly.

### The LittleX graph

LittleX is a small social-network schema built on Jac's object-spatial
primitives:

- **Nodes:** `Profile` (user), `Tweet`, `Channel`, plus a `Root` anchor.
- **Edges (typed):** `Follow` (Profile → Profile), `Post` (Profile →
  Tweet — author relationship), `Like` (Profile → Tweet), `Comment`,
  `Member` (Profile → Channel).
- **Walkers:** small mobile programs that "land" on a node and traverse
  its outgoing edges. The most-used walker, `load_feed`, lands on a
  `Profile` and collects every reachable `Tweet`.

This matters because every benchmark measures *what happens when a
walker traverses a node's edges* — and that traversal is the operation
the topology index optimises.

### Fan-out

**The total number of outgoing edges from a node, regardless of edge
type.**

If a user has:

- 50 `Follow` edges (50 people they follow),
- 10 `Post` edges (10 tweets they wrote),
- 5 `Like` edges,
- 2 `Member` edges (channels they joined),

then their **fan-out = 67**. Fan-out is a *structural* property of a
single node — "how connected is this user?" In the benchmarks we set
fan-out synthetically: `fan_out=200` means each test user has exactly
200 outgoing edges, mixed across types in a controlled ratio.

**Real-world analogue:** the total in-degree-of-relationships of an
account. Mature accounts have higher fan-out (more follows, more posts,
more channel memberships, etc.). Fresh accounts have low fan-out.

### Selectivity

**The fraction of a node's outgoing edges that satisfy a given
predicate.**

If a walker writes `[my_profile-->(?:Tweet)]`, the predicate is "edge
target is a `Tweet` node." If 10 of the 200 outgoing edges point to a
`Tweet`, the selectivity of that predicate is **10/200 = 5%**.

Selectivity is always *relative to a query*. The same node has
different selectivities for different walkers:

- For `-->(?:Tweet)` it might be 5% (10 of 200).
- For `-->(?:Profile)` it might be 70% (140 follows of 200).
- For `-->(?:Channel)` it might be 1%.

**Why it matters:** without an index, a walker has to *visit* every
outgoing edge and check the target type. Cost is proportional to
fan-out. With the topology index, the runtime knows up front which
edges match the predicate and only visits those. Cost is proportional
to fan-out × selectivity.

### A worked example

A user node with **fan_out=200** and **5% selectivity for `(?:Tweet)`**:

- 10 edges point to `Tweet` nodes (the "interesting" ones for `load_feed`)
- 190 edges point to `Profile`/`Channel`/etc. (the "noise" for `load_feed`)

`load_feed` wants the 10 tweet edges.

- **Naive AM** scans all 200, filters in Python, returns 10. Work ∝ 200.
- **Enhanced AM + Filter Pushdown** consults the index, gets the 10
  matching edges directly, returns them. Work ∝ 10.

That ratio (200 / 10 = 20×) is roughly the speedup the index buys you
at this point. The benchmark numbers (e.g. 191× at the most extreme
selectivity) are bigger because the in-Python filter loop is much more
expensive per edge than an index lookup, so the constant factor
compounds the asymptotic ratio.

### Cold vs warm

- **Cold:** the walker's first run, nothing in cache. Disk / network
  round-trip per node.
- **Warm:** subsequent runs against the same data, with the L1/L2 cache
  populated. Optimistically what a busy production server sees.

We report cold numbers when measuring the optimization itself, warm
numbers when measuring "best case under load."

---

## Part 2 — The Six Benchmarks

For each benchmark this section covers: **(a) the real-world scenario**,
**(b) what's varied**, **(c) what's measured**, **(d) what "good" looks
like**, and **(e) the bottom-line claim it supports**.

---

### Chart 1 — Selectivity Sweep

**(a) Real-world scenario.** A user opens their feed. Their profile
node has hundreds of outgoing edges of mixed types (follows, channels,
likes, posts) and the feed walker only cares about the `Tweet`-typed
ones. We want to know: as the *fraction* of interesting edges shrinks,
does the runtime get faster (good — the index is paying off), or does
it stay slow (bad — it's still scanning everything)?

**(b) Independent variable.** Selectivity, in five steps:
50%, 20%, 10%, 5%, 2%. That is: of every 200 outgoing edges, the
number that are tweet edges is 100, 40, 20, 10, 4 respectively.

**(c) Constant.** Fan-out is fixed at 200 for every measurement.

**(d) Measured.** Median `load_feed` latency, in ms, with the topology
index ON.

**(e) What "good" looks like.** A line that drops sharply as selectivity
drops. Cost should be ∝ selectivity, not constant. A flat line at any
selectivity would mean the runtime is still scanning.

**(f) Real-world translation.** This benchmark answers *"if a user has
lots of relationships but only a few of them are the kind we're
searching for, can the runtime skip the rest?"* Yes: at 2% selectivity
(4 tweets among 196 follows/channels), Enhanced AM + FP returns in
0.47 ms vs 88 ms for the same walker without the index. **191×
speedup.** The index is doing exactly what indexes are supposed to do —
replacing a full edge scan with a direct lookup.

---

### Chart 2 — Fan-out Sweep

**(a) Real-world scenario.** A user account *grows*. Over time it
accumulates more follows, more channel memberships, more likes. Total
fan-out goes up. The question is: does the cost of loading their feed
scale linearly with that growth, or does the index keep cost roughly
flat?

**(b) Independent variable.** Total fan-out: 50, 100, 200, 400, 500.

**(c) Constant.** Selectivity ~5% (so the *fraction* of tweet-edges
stays the same; the absolute count of returned tweets grows from
3 → 25 across the sweep).

**(d) Measured.** Median `load_feed` latency.

**(e) What "good" looks like.** A *sublinear* curve. If cost grows with
fan-out the runtime is doing O(fan-out) work — it's scanning. If cost
is roughly constant or grows only with the number of *returned* tweets,
the runtime is doing O(matches) work — it's using the index.

**(f) Real-world translation.** Without the index (Naive AM): 0.89 ms
→ 7.0 ms across the sweep — a **7.9× cost increase** for a 10× growth
in connectivity. This is roughly linear, exactly what you'd expect from
a full scan. With the index (Enhanced AM + FP): 0.45 ms → 1.22 ms —
a **2.7× cost increase** for the same 10× growth. The cost is
dominated by the *number of tweets returned*, not the *number of edges
scanned*. **This is the cleanest visual evidence that the index is
structural, not constant-factor.**

---

### Chart 3 — User Archetype Sweep

**(a) Real-world scenario.** Real users aren't synthetic. They cluster
into recognizable types. We measure five archetypes that each stress
the system differently:

| Archetype | Follows | Tweets | Total fan-out | load_feed shape |
|---|---|---|---|---|
| **Lurker** | many | ~0 | high | Worst case for a scanner: huge fan-out, very few interesting edges. |
| **Celebrity** | few | many | medium | Their own posts dominate. Selectivity is *high*; index helps less. |
| **Power User** | moderate | moderate | medium | Balanced — closest to "average" user. |
| **Bot/Spammer** | extreme | extreme | ~750 | The largest absolute fan-out in the suite. |
| **Channel Admin** | few | few | low | Mostly channel-membership edges; few followees, few tweets. |

**(b) Independent variable.** The archetype itself — there's no axis
to sweep. Each archetype is one bar group.

**(c) Constant.** Test scale = 0.5x of full data set (Lurker uses 0.1x
because of an L1-cache anomaly at 0.5x).

**(d) Measured.** Median `load_feed` latency for each archetype × each
backend.

**(e) What "good" looks like.** Wins on the *high fan-out* archetypes
(Lurker, Bot/Spammer) where the scanner suffers most. Indifference
between archetypes for backends that don't depend on selectivity
(Neo4j is roughly flat — typed traversal is O(matches) by construction).

**(f) Real-world translation.** This benchmark is the most realistic of
the suite because it doesn't fix one variable at a time — it presents a
*workload mix* you'd actually see in production. The cleanest single
result on the chart is **Bot/Spammer 0.5x: SQLAlchemy fair-ORM 70.7 ms
→ PG hand-tuned 22.3 ms** — same database, two implementations, expert
tuning wins by 3.2×. That's not even the index story; it's the
orthogonal "tuning matters" story that holds without any Jac caveats.

---

### Chart 4 — Write-Then-Read Latency & Visibility

**(a) Real-world scenario.** Three different write-then-read patterns,
each testing a different consistency property:

- **S1: Self write-read.** Alice posts a tweet, then refreshes her own
  feed. *Real-world question:* how fast does the system show me my own
  writes? (Read-your-own-writes consistency.)
- **S2: Cross-user write-read.** Alice posts. Bob (already following
  Alice) refreshes. *Real-world question:* how fast does Alice's post
  propagate to Bob's view?
- **S3: Follow-then-read.** Bob follows Alice for the first time, then
  immediately refreshes. *Real-world question:* are Alice's existing
  tweets in Bob's feed yet, or does Bob need to wait/refresh?

**(b) Independent variable.** The scenario type (S1, S2, S3).

**(c) Constant.** Same Alice, same Bob, same dataset. Only the
write/read sequence changes.

**(d) Measured.** Three numbers per scenario:

1. **Write latency** (ms) — time to commit the write.
2. **Read latency** (ms) — time for the subsequent feed read.
3. **Visibility** (%) — does the new content actually appear in the
   read result? 100% = always, 0% = never.

**(e) What "good" looks like.** 100% visibility on all three scenarios
+ sub-10 ms latencies on both write and read.

**(f) Real-world translation.** Two key findings:

- **All backends pass S1 and S2 at 100% visibility.**
  Read-your-own-writes works everywhere.
- **All Jac variants fail S3 at 0% visibility.** When Bob follows
  Alice and immediately reads his feed, Alice's existing tweets do
  *not* appear. This is a *correctness property* of the topology
  index: the index caches "who Bob follows" and the new follow edge is
  not visible until the cache is invalidated. SQL/Neo4j backends don't
  have this gap because they're stateless — every read computes the
  follower set fresh.

This is **a real engineering tradeoff**, not a bug to hide: the index
makes reads faster by caching structural state, and that cached state
has to be reconciled with new edges. The paper should frame it as
*"the topology index trades freshness for read speed; applications
that need follow-graph freshness need a cache-invalidation strategy."*

---

### Chart 5 — get_profile

**(a) Real-world scenario.** Visiting someone's profile page. The
system needs to fetch: the profile's basic fields (username, bio), the
follower count or list, and a small set of recent tweets — all in one
cohesive payload.

**(b) Independent variable.** Number of followers the target profile
has: 50, 200, 500.

**(c) Constant.** The query shape is fixed (`get_profile(username)`).

**(d) Measured.** Cold latency in ms, per backend, at each follower
count.

**(e) What "good" looks like.** Latency that's roughly *flat* with
follower count (the system isn't doing O(followers) work) and low
absolute numbers.

**(f) Real-world translation.** This is a *graph traversal* benchmark
— exactly the workload graph databases were built for. Neo4j wins
handily (1.4–1.8 ms) because Java in-process traversal is its native
operation. Hand-tuned Postgres is second (5.9–7.4 ms) by aggregating
the entire profile into JSON inside the database with one round-trip.
Fair-ORM SQLAlchemy slowly grows with follower count (11.5 → 14.9 ms)
because Python ORM serialization scales with the result size. Jac
variants are flat at ~8–12 ms. **Take-away:** for graph-shaped reads,
native graph engines are still the natural fit, and "do the join
inside the database" beats "do the join in the application layer"
every time.

---

### Chart 6 — delete_tweet

**(a) Real-world scenario.** A user deletes one of their tweets. The
system has to: locate the tweet, remove it, and clean up referential
edges (likes pointing at it, comments pointing at it).

**(b) Independent variable.** None — single point per backend.

**(c) Constant.** Same workload: a user with 50 owned tweets deletes
one of them.

**(d) Measured.** Cold latency in ms.

**(e) What "good" looks like.** Sub-10 ms for a single-PK delete with
referential cleanup.

**(f) Real-world translation.** This benchmark exists to test the
*write* path on a graph mutation, not just the read path. Neo4j wins
(2.9 ms). Hand-tuned Postgres second (5.9 ms). The Jac variants are
3–9× slower than the K8s baselines (Naive AM 27 ms, Enhanced AM + FP
19.7 ms). **Honest take-away:** the topology-index optimisation is a
*read* contribution. Writes on jac-scale pay a per-request overhead
(HTTP + Flask + walker dispatch + cache-maintenance) that the K8s
baselines don't, and that overhead dominates a single-PK delete.
Including this chart is important for intellectual honesty — a paper
that only shows reads invites the question "and the writes?"

---

## Part 3 — How to Present This

If you're presenting these to a non-Jac audience, the easiest narrative
arc is:

1. **Start with the structural definitions** (fan-out, selectivity,
   the LittleX graph). Five minutes. This is the hardest part for the
   audience and skipping it makes everything else confusing.
2. **Then the two index sweeps (charts 1 & 2)** — they prove the index
   works, in two complementary ways: "fix fan-out, vary noise" and
   "fix noise, vary fan-out." These are the headline.
3. **Then the archetype sweep (chart 3)** — it shows the index works
   on realistic mixed workloads, not just synthetic axes.
4. **Then write-then-read (chart 4)** — frame as the *tradeoff* slide.
   Index gives you fast reads but trades S3 visibility. This is where
   you preempt the obvious reviewer question.
5. **Then get_profile (chart 5) and delete_tweet (chart 6)** — round
   out the picture with non-feed reads and writes. Acknowledge where
   Jac doesn't win. The paper is stronger for showing both sides.

---

## Appendix — Backends Compared

| Backend | What it is |
|---|---|
| **Naive AM** | Pre-pushdown Jac runtime — no topology index. Baseline for measuring the index contribution. |
| **Enhanced AM + Filter Pushdown** | Post-pushdown Jac runtime + topology index + filter pushdown. The contribution under evaluation. |
| **SQLAlchemy** | Flask + SQLAlchemy 2.0 + psycopg, fair indexes + selectinload. Idiomatic ORM-driven Postgres. |
| **PG hand-tuned** | Flask + raw psycopg, expert schema (composite covering indexes, pg_trgm, JSON aggregation in the database). |
| **Neo4j** | Neo4j 5 community, indexed Profile nodes, typed traversal. The native graph baseline. |
