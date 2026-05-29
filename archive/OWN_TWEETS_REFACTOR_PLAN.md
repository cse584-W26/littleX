# Own-Tweets Selectivity — Cross-Baseline Refactor Plan

## Goal

Implement a `load_own_tweets` endpoint on every baseline so the fan-out=200 selectivity sweep can time a client-side round trip (network latency included) for an apples-to-apples comparison across:

1. Jac naive SAM (`littleX_FULLSTACK` on main jaseci branch)
2. Jac filter pushdown (`littleX_FULLSTACK` on `filter_pushdown` jaseci branch)
3. Jac + SQLAlchemy (`littleX_sqlalchemy_jac`)
4. Postgres hand-tuned (`littleX_postgres_handtuned`)
5. SQLAlchemy pure (`littleX_sqlalchemy`)

Bench timing happens **client-side** around one HTTP request. No server-reported timers.

## Target topology (Jac side)

**Before:**

```
Root → Profile
       ├── Post → Tweet
       ├── Member → Channel → ChannelPost → Tweet
       └── Follow → Profile
```

**After:**

```
Root ── Post → Tweet
  ├─── Member → Channel → ChannelPost → Tweet
  ├─── Follow → Root                      (cross-user)
  └─── Profile                            (identity data blob)
```

Own-tweets walker:

```
walker load_own_tweets {
    can run with Root entry {
        report [here-->(?:Tweet)];
    }
}
```

One SAM bucket lookup, one type filter, one L2 round trip on cold path.

## Selectivity semantics

- User's Root carries `N` Post→Tweet edges + `M` Member→Channel edges.
- `fan_out = N + M`, `selectivity_pct = N / fan_out * 100`.
- Sweep: `fan_out=200`, `N ∈ {4, 10, 20, 40, 100}` → 2%, 5%, 10%, 20%, 50%.

## SQL side — channel parity

PG hand-tuned and SQLAlchemy pure currently have no channels. Add:

- `channels(id, name, description)`
- `channel_members(user_id, channel_id)` with `PK(user_id, channel_id)` and `INDEX(user_id)`

This is needed for symmetric setup load on the driver (the SQL query itself doesn't need the channels — it just reads `tweets WHERE author_id=me` — but the *user's data has the same shape* across backends). In practice SQL's type-partitioned tables make the selectivity sweep flat on the query side; that *is* the expected asymmetry the plot should expose.

## Endpoint contract (identical across backends)

- Method: `GET /walker/load_own_tweets` (Jac) or `GET /load_own_tweets` (Flask/FastAPI)
- Auth: existing session/JWT header
- Response:

  ```json
  {
    "data": {
      "result": [
        {"id": "...", "content": "...", "created_at": "...", "author_username": "...",
         "likes": ["alice"], "comments": [{"username": "bob", "content": "...", "created_at": "..."}]}
      ]
    }
  }
  ```

Response shape matches `load_feed` so driver can reuse the same JSON unpacker.

## Cross-user read permission (Jac only)

Flattening Tweets onto Root means other users' followee-feed traversal no longer lands on Profile before reaching Tweets. Solution:

- `setup_profile` grants `ConnectPerm` on **Root** (not just Profile).
- `follow_user` creates `Root →:Follow:→ Root`.
- `load_feed` becomes `[here-->(?:Tweet)] + [[here->:Follow:->]-->(?:Tweet)]`.

**Blocker check:** confirm `grant(here, level=ConnectPerm)` is legal on a Root anchor via the mcp__jac server before proceeding.

## File-change matrix

| File | Change |
|---|---|
| `littleX_FULLSTACK/server.jac` (main) | Flatten topology, add `load_own_tweets`, update `load_feed`, `create_tweet`, `create_channel`, `follow_user`, `bench_feed` |
| `littleX_FULLSTACK/server.jac` (`filter_pushdown` branch) | Same edits |
| `littleX_sqlalchemy_jac/.../walker.py` | Add `load_own_tweets` route |
| `littleX_postgres_handtuned/src/schema.sql` | `channels` + `channel_members` tables |
| `littleX_postgres_handtuned/src/routes/walker.py` | `create_channel`, `load_own_tweets` |
| `littleX_sqlalchemy/src/models.py` | `Channel`, `ChannelMember` |
| `littleX_sqlalchemy/src/routes/walker.py` | `create_channel`, `load_own_tweets` |
| `littleX-benchmarks/bench_own_tweets_selectivity.py` | New shared driver |
| `littleX-benchmarks/core.py` | Add `load_own_tweets()` client method |

## Benchmark driver

One script, reused by pointing at different `-u` URLs:

```python
# bench_own_tweets_selectivity.py
# Configs: fan_out=200, N ∈ {4,10,20,40,100}
# For each config:
#   - create user
#   - create N tweets + (200-N) channels (setup, untimed)
#   - warm up once
#   - 5 timed runs: t=perf_counter(); requests.get("/load_own_tweets"); t_ms = ...
#   - write row: fan_out,n_tweets,n_channels,selectivity_pct,median_ms,mean_ms,min_ms,max_ms
```

## Data migration

Benchmark data is disposable. Redeploy clean:

- Mongo: `teardown_mongo_k8s.sh && deploy_mongo_k8s.sh`
- PG handtuned: `teardown_handtuned_k8s.sh && deploy_handtuned_k8s.sh`
- SQLAlchemy: drop/recreate schema on startup

## Phasing

**Phase 1 — verify & stub** (half day)

1. mcp__jac validate: `grant(here, ConnectPerm)` on Root entry
2. Write `load_own_tweets` walker reading from `here` (Root) — falls back gracefully if tweets still on Profile (it'd return empty and we'd know to move them)
3. Add PG + SQLAlchemy channel schemas and endpoints

**Phase 2 — topology flip** (half day)

1. Move `create_tweet` / `create_channel` / `follow_user` to attach to Root
2. Update `load_feed` / `bench_feed` to match

**Phase 3 — benchmark & plot**

1. Redeploy all four K8s stacks
2. Run sweep, write CSVs
3. Update `combined_charts/self_tweets_selectivity/plot_selectivity.py` to point at the new CSV paths and use the unified `median_ms` column name

## Open questions (flag before merging)

1. Does Jac allow `grant(here, ConnectPerm)` on Root? — Verify via mcp__jac
2. `load_own_tweets` response: include likes+comments (match `load_feed`) or ID-only (match `bench_feed`'s `ms_my_tweets`)? **Answered: include, for `load_feed` parity.**
3. After topology flip, `visit_profile` for cross-user views needs Root discovery. Map username → Profile still works; Profile must reference its Root. Add back-edge `Profile → Root` or store `root_jid` on Profile.
