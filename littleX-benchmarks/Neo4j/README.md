# LittleX Neo4j Baseline

This directory provides a **Neo4j database baseline** for the LittleX
benchmark suite. It is the graph-DB counterpart of the SQLAlchemy backend
in [`littleX_sqlalchemy_jac/`](../../littleX_sqlalchemy_jac/) and runs the
**same workloads** that the Jac benchmarks run, against the **same LittleX
schema**.

## Thesis

> Jac lets you write graph code without manually defining schemas, indexes,
> or query plans. With topology indexing + filter pushdown, you don't pay
> for that abstraction — you match or beat hand-tuned SQL (SQLAlchemy) and
> a mature graph DB (Neo4j) on the same workloads.

Neo4j is run here in its **natural, indexed configuration** — there is no
artificial "INDEX OFF" mode. As a database baseline, what we want from
Neo4j is the floor it sets when used correctly. The previous version of
this folder simulated an OFF mode by hand-writing a label-filter-after-scan
Cypher query; that has been removed because no Neo4j developer would write
that and it muddied the comparison.

## What's in here

| File | Purpose |
|---|---|
| [`k8s/neo4j.yaml`](k8s/neo4j.yaml) | Single-instance Neo4j Deployment + Service for the same Kubernetes namespace where jac-scale runs. **Required for the fair "Option 1" comparison** described below. |
| [`deploy_neo4j_k8s.sh`](deploy_neo4j_k8s.sh) | Applies `k8s/neo4j.yaml`, waits for the pod to be Ready, and starts a `kubectl port-forward` so the benchmark scripts can talk to Neo4j through the same network path that jac-scale benchmarks use. |
| [`teardown_neo4j_k8s.sh`](teardown_neo4j_k8s.sh) | Stops the port-forward and deletes the in-cluster resources. |
| [`neo4j_littlex_schema.py`](neo4j_littlex_schema.py) | Shared module: connection helpers, the full LittleX schema (Profile/Tweet/Channel + Follow/Post/Member/ChannelPost), constraints, and walker-equivalent operations (`create_user`, `create_tweet`, `follow_user`, `like_tweet`, `delete_tweet`, `load_feed`, `create_channel`). |
| [`neo4j_init_littlex.py`](neo4j_init_littlex.py) | Wipes the DB, installs LittleX constraints, and (optionally) seeds from `little_x_dataset.json`. Run this once before any benchmark. |
| [`neo4j_filter_pushdown.py`](neo4j_filter_pushdown.py) | **One-to-one port** of [`bench_filter_pushdown.py`](../bench_filter_pushdown.py) and [`benchmarks/bench_filter_pushdown.py`](../../littleX_sqlalchemy_jac/benchmarks/bench_filter_pushdown.py). Times the same three needle-in-a-haystack scenarios (`follow_user`, `like_tweet`, `delete_tweet`) at the same scales. Single-curve baseline. CSV columns are byte-compatible with the Jac and SQLAlchemy CSVs. |
| [`neo4j_evaluation.py`](neo4j_evaluation.py) | Topology traversal sweep — same `CONFIGS` grid as [`bench_evaluation.py`](../bench_evaluation.py). Single-curve baseline (no artificial OFF mode). Outputs `neo4j_results.csv` and panel charts. |
| [`generate_combined_charts.py`](generate_combined_charts.py) | Stitches the Jac, SQLAlchemy, and Neo4j CSVs into shared-axis overlay charts that directly support the thesis above. |
| [`init_neo4j_db.py`](init_neo4j_db.py), [`init_neo4j_db_batched.py`](init_neo4j_db_batched.py), [`neo4j_selective.py`](neo4j_selective.py), [`neo4j_single_hop.py`](neo4j_single_hop.py), [`neo4j_feed_cold.py`](neo4j_feed_cold.py), [`neo4j_load_feed.py`](neo4j_load_feed.py) | Earlier scripts kept for reference. The new files above supersede them for the published baseline. |

## Fairness: why Neo4j must run inside the same Kubernetes cluster

The Jac side of LittleX runs on a Kubernetes cluster as **jac-scale**, which
backs its tiered memory hierarchy with MongoDB (L3) and Redis (L2). Every
L1-miss read in jac-scale therefore pays at least one in-cluster network
hop, and on a cold cache it pays two (Redis MGET + Mongo query).

If we benchmarked that jac-scale deployment against a Neo4j running as a
local Docker container on the benchmark host, **Neo4j would pay zero
network hops** for the same operation while Jac pays one or two. For the
sub-millisecond filter-pushdown / `like_tweet` / `follow_user` queries that
this baseline is built around, the network round-trip dominates the actual
work — Jac would look 2-10x slower than Neo4j *purely because of where the
bytes have to travel*, not because of anything about the language abstraction
or topology indexing.

That is not Jac's abstraction tax. It is a deployment topology tax, and it
would invalidate the comparison.

**The fix is to put Neo4j into the same cluster.** Both backends then take
the path:

```
benchmark host -> kubectl port-forward -> ClusterIP service -> backend pod
```

Both pay one CNI hop and one port-forward hop. Differences in latency
become attributable to the backend itself, which is the only thing the
benchmark is supposed to measure. This is what `k8s/neo4j.yaml` and
`deploy_neo4j_k8s.sh` exist to make easy.

## Prerequisites

1. A Kubernetes cluster with `kubectl` configured (the same cluster where
   `littleX_FULLSTACK/deploy.sh` brings up jac-scale). Local Docker is also
   supported as a quick-test path — see "Alternative" below — but it is not
   the configuration to publish numbers from.
2. Python venv with `neo4j` and `matplotlib`:
   ```bash
   pip install neo4j matplotlib
   ```

## Canonical run (Kubernetes — Option 1, fair comparison)

This is the configuration whose numbers should go into the paper.

### 1. Bring up jac-scale (the existing jac-scale deployment)

In one terminal, from `littleX_FULLSTACK/`:

```bash
./deploy.sh
```

This spins up the jaseci pod plus its Mongo and Redis sidecars, and
forwards the API to `localhost:8080`. The Jac benchmarks under
`littleX-benchmarks/` will hit that endpoint.

### 2. Bring up Neo4j in the *same* cluster

In another terminal, from this folder:

```bash
./deploy_neo4j_k8s.sh
```

That applies [`k8s/neo4j.yaml`](k8s/neo4j.yaml), waits for the pod to be
Ready, and starts a `kubectl port-forward svc/neo4j 7687:7687` so the
benchmark scripts can reach Neo4j via `bolt://localhost:7687`. The path
through the cluster matches what jac-scale takes via its own port-forward,
so the network topologies are symmetric.

Useful environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `NAMESPACE` | `default` | K8s namespace — set this if jac-scale is in a non-default namespace. |
| `LOCAL_BOLT_PORT` | `7687` | Local port the benchmark scripts will dial. |
| `TIMEOUT` | `240` | Seconds to wait for the Neo4j pod to become Ready. |

### 3. Run the benchmarks

The Python scripts have not changed — they connect to whatever bolt URI you
give them. With the port-forward up:

```bash
python neo4j_init_littlex.py    --uri bolt://localhost:7687 --password ''
python neo4j_filter_pushdown.py --uri bolt://localhost:7687 --password '' -r 10
python neo4j_evaluation.py      --uri bolt://localhost:7687 --password '' -r 10
```

Use `--password ''` because `k8s/neo4j.yaml` sets `NEO4J_AUTH=none`. The
service is only reachable inside the cluster and through the local
port-forward, so this is safe for benchmarking.

### 4. Run the corresponding Jac benchmarks against jac-scale

In yet another terminal, from `littleX-benchmarks/`:

```bash
python bench_filter_pushdown.py -u http://localhost:8080 -r 10
python bench_evaluation.py      -u http://localhost:8080 -r 10
```

Both backends are now being measured through the same kind of path
(benchmark host → port-forward → cluster → backend pod), so latency
differences reflect the backend, not the network.

### 5. Tear down

```bash
./teardown_neo4j_k8s.sh
```

(Then `./teardown.sh` from `littleX_FULLSTACK/` for jac-scale.)

## Alternative: local Docker (quick check, NOT for publishing)

If you just want to smoke-test that the scripts work without touching
Kubernetes, you can run Neo4j as a local container:

```bash
docker run -d --name littleX-neo4j \
    -p 7474:7474 -p 7687:7687 \
    -e NEO4J_AUTH=none \
    neo4j:5-community
```

Then run the same `neo4j_init_littlex.py` / `neo4j_filter_pushdown.py` /
`neo4j_evaluation.py` commands shown in step 3 of the canonical run above
(the scripts default to `bolt://localhost:7687` so you can drop the
`--uri` flag). Tear down with `docker rm -f littleX-neo4j`.

**Do not put numbers from this configuration on a chart with jac-scale
numbers** — see the "Fairness" section above for why. This path exists only
as a way to verify the schema and queries before committing to a full
cluster run.

## Combined comparison charts

After you've run the Neo4j benchmarks **and** the corresponding Jac and
SQLAlchemy benchmarks, overlay everything onto shared axes:

```bash
python generate_combined_charts.py
```

This produces:

- `combined_charts/filter_pushdown_combined.png` — three single-curve
  backends (Jac, SQLAlchemy, Neo4j) overlaid for each scenario. The story:
  *Jac sits on or below the mature SQL and graph-DB floors.*
- `combined_charts/evaluation_combined.png` — Jac OFF, Jac ON, and Neo4j
  on shared selectivity and fan-out axes. The story: *Jac OFF was the
  pre-pushdown regression; Jac ON catches up to Neo4j.*

Missing CSVs are silently skipped, so partial runs still produce useful
output.

## Why no "OFF" mode?

A database baseline answers exactly one question:

> What does a mature, production system achieve on this exact workload?

It's a **floor**, not a comparison subject. We're not trying to show that
Neo4j is bad at something — we're trying to show that Jac ON has caught up
to (or beaten) what mature graph DBs already do.

The OFF/ON axis belongs in the **Jac** benchmarks because it represents the
*before/after* of the filter-pushdown contribution — that's the result the
paper is reporting. Neo4j has no equivalent before/after; it's just a fixed
external reference point. Forcing it into a fake OFF mode would only make
the chart misleading.

## CSV portability

All CSVs in this folder are designed to merge cleanly with their Jac and
SQLAlchemy counterparts:

| Bench | CSV columns |
|---|---|
| Filter pushdown (all 3 backends) | `operation, scale, n, median_ms, mean_ms, min_ms, max_ms` |
| Topology eval — Jac | `fan_out, n_tweets, n_channels, selectivity_pct, off_*, on_*, speedup, ...` |
| Topology eval — Neo4j (this folder) | `fan_out, n_tweets, n_channels, selectivity_pct, neo4j_median_ms, neo4j_mean_ms, neo4j_min_ms, neo4j_db_hits` |

The combined chart generator joins on `(fan_out, n_tweets, n_channels)`.
