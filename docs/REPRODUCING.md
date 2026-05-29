# Reproducing the paper's results from scratch

This guide reproduces the three result figures in the paper
*"The Database Is the Language"* (see the PDF / [`EVALUATION_ANALYSIS.md`](EVALUATION_ANALYSIS.md)):

| Figure | What | How it's produced |
|---|---|---|
| **Fig 4** — Developer burden (LOC / DBLOC) | static code analysis, **no servers** | `results/fig4_developer_burden/plot_loc_dbloc.py` |
| **Fig 5** — Fan-out sweep @ 5% selectivity | `load_feed`, fan-out 50→1000 | run each backend → `compare.py` |
| **Fig 6** — Selectivity sweep @ fan_out=1000 | `load_feed`, selectivity 2→75% | run each backend → `compare.py` |

The paper compares 4 backends (we dropped the "Jac Adj List" curve): **Jac GTI+FP**,
**Neo4j**, **Hand-Tuned Postgres**, **SQLAlchemy**.

> **Status legend:** ✅ = verified end-to-end on this machine · 🟡 = documented from the
> scripts, pending live re-verification.

---

## 0. Prerequisites (once)

```bash
# A running Kubernetes cluster (minikube here) + docker + jac + kubectl
minikube status            # must be Running
kubectl cluster-info       # control plane reachable
which jac docker kubectl

# Benchmark scripts run from this Python venv (has requests, matplotlib, psutil):
PY=/home/savini98/repos/littleX/littleX_sqlalchemy/.venv/bin/python
# If recreating it:  python3 -m venv .venv && .venv/bin/pip install requests matplotlib psutil numpy
```

**Only one backend at a time** — every HTTP backend uses `localhost:8080`, all live in the
`default` namespace, and the Jac teardown clears that namespace. Tear down each backend
before deploying the next. Order doesn't matter; below is Jac → SQLAlchemy → hand-tuned PG → Neo4j.

---

## ⚠️ Gotchas that will bite you (read first)

These are the real issues hit during reproduction:

1. **Jac uses a *different* bench script than the SQL/Neo4j backends.**
   - **Jac** has no `load_own_tweets` endpoint — it uses the **`bench_feed` walker**, driven by
     **`bench_evaluation.py`** (columns `on_median_ms` = GTI+FP, `off_median_ms` = no-index).
   - **SQLAlchemy / PG / Neo4j** expose **`load_own_tweets`**, driven by
     **`bench_own_tweets_selectivity.py`** (column `server_traversal_median_ms`).
2. **Jac image build is slow and `deploy.sh` kills it at 180s.** On a cold machine the jaseci
   image installs *inside the pod* (apt + git clone + pip). `deploy.sh` waits only 180s for
   pod-Ready, then `kill`s the deploy. Run the underlying `jac start` directly (below) and
   wait yourself, **or** raise `TIMEOUT` in `deploy.sh`.
3. **`/user/register` schema is `{username, password}`** (not `email`). Sending `email`
   returns HTTP 422. (`core.py` already sends the right fields.)
4. **No `clear_data` walker on the Jac app → re-running collides** (`USER_EXISTS`, HTTP 400),
   because `bench_evaluation.py` reuses fixed per-config emails. Fix: give each run a fresh
   user namespace via the `BENCH_TAG` env var (supported by `bench_evaluation.py`), **or**
   restart the jaseci pod between runs.
5. **Neo4j is reached via the FastAPI HTTP wrapper, not the bolt driver.** The paper's Neo4j
   curve comes from `littleX_neo4j_http/` (so the bench talks HTTP on 8080 — **no `neo4j`
   Python package needed in the venv**). You still deploy the Neo4j *DB* pod separately.
6. **The bench `CONFIGS` grid must be set per figure** — `bench_evaluation.py` has a single
   hardcoded `CONFIGS` list; swap it between the Fig 5 (fan-out) and Fig 6 (selectivity) sets.

---

## Fig 4 — Developer burden (no servers needed) ✅

The numbers are a static code-analysis result (DBLOC/LOC per the rubric — see
[`DEVELOPER_BURDEN_EVALUATION.md`](DEVELOPER_BURDEN_EVALUATION.md)):

```bash
cd results/fig4_developer_burden
$PY plot_loc_dbloc.py        # -> loc_dbloc_refactored.png / .pdf
```

The counts are in `plot_loc_dbloc.py`: `SLOC=[135,268,408,379]`, `DBLOC=[30,137,243,257]`
for `[Jac, Neo4j, Hand-Tuned PG, SQLAlchemy]` — matching the paper's Figure 4 exactly. To
re-derive from scratch, re-count DBLOC/LOC over the common LittleX endpoints in each baseline.

---

## Backend 1 — Jac GTI+FP ✅ (verified)

**Deploy** (from-scratch, builds the `filter_pushdown` jaseci image):

```bash
# 1. Pin the runtime branch (the ONLY edit needed to run Jac):
#    littleX_FULLSTACK/jac.toml  →  [plugins.scale.kubernetes]  jaseci_branch = "filter_pushdown"

# 2. Deploy directly (NOT deploy.sh — its 180s timeout kills a cold build):
cd littleX_FULLSTACK
nohup jac start main.jac --no-dev --no_client --scale --experimental > /tmp/jac_deploy.log 2>&1 &

# 3. Wait for the app pod to be Ready (image builds in-pod; can take several minutes):
kubectl get pods -n default -l app=jaseci -w        # until 1/1 Running

# 4. Port-forward + health check:
kubectl port-forward svc/jaseci-service 8080:8000 -n default &
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8080/docs   # expect 200
```

**Run the sweeps** (`bench_evaluation.py`, `bench_feed` walker, 30 trials):

```bash
cd littleX-benchmarks

# Fig 6 — selectivity sweep @ fan_out=1000. CONFIGS (fan_out, n_tweets, n_channels):
#   (1000,20,980)(1000,50,950)(1000,100,900)(1000,200,800)(1000,300,700)(1000,500,500)(1000,750,250)
BENCH_TAG=f6_ $PY bench_evaluation.py -u http://localhost:8080 -r 30 --output runs/jac_fig6

# Fig 5 — fan-out sweep @ ~5% selectivity. Edit CONFIGS in bench_evaluation.py to:
#   (50,3,47)(100,5,95)(200,10,190)(400,20,380)(500,25,475)(750,38,712)(1000,50,950)
BENCH_TAG=f5_ $PY bench_evaluation.py -u http://localhost:8080 -r 30 --output runs/jac_fig5
```

Use a **fresh `BENCH_TAG` each run** (avoids the `USER_EXISTS` collision). Output `results.csv`
columns: `on_median_ms` (Jac GTI+FP curve), `off_median_ms` (no-index), `speedup`, `l1` (nodes
materialized — should equal the tweet count when pushdown works).

**Teardown:** `littleX_FULLSTACK/teardown.sh`

---

## Backend 2 — SQLAlchemy / Postgres 🟡

```bash
cd littleX_sqlalchemy && ./deploy_sqlalchemy_k8s.sh           # Postgres + Flask pods, port-forward 8080
# wait for both pods Ready, then:
cd ../littleX-benchmarks
$PY bench_own_tweets_selectivity.py -u http://localhost:8080 -r 30 \
    --endpoint-prefix "" --auth-scheme bearer-username --warmup 20 --output runs/sqlalchemy
# teardown: cd ../littleX_sqlalchemy && ./teardown_sqlalchemy_k8s.sh
```

Self-seeding; reset between figures with `POST /function/clear_data`. Column to read:
`server_traversal_median_ms`. *(The single `bench_own_tweets_selectivity.py` run yields both
the fan-out and selectivity points if its internal config covers them — verify and, if needed,
run twice with the two config sets like the Jac script.)*

---

## Backend 3 — Hand-Tuned Postgres 🟡

```bash
cd littleX_postgres_handtuned && ./deploy_handtuned_k8s.sh    # Postgres + Flask, port-forward 8080
cd ../littleX-benchmarks
$PY bench_own_tweets_selectivity.py -u http://localhost:8080 -r 30 \
    --endpoint-prefix "" --auth-scheme bearer-username --warmup 20 --output runs/handtuned
# teardown: cd ../littleX_postgres_handtuned && ./teardown_handtuned_k8s.sh
```

Same `/function/*` API as SQLAlchemy (it has **no bench scripts of its own** — reuse the
SQLAlchemy bench, just point `-u` at it). Column: `server_traversal_median_ms`.

---

## Backend 4 — Neo4j (via FastAPI HTTP wrapper) 🟡

```bash
# 1. Deploy the Neo4j DB pod (NEO4J_AUTH=none) and load schema/data:
cd littleX-benchmarks/Neo4j && ./deploy_neo4j_k8s.sh
$PY neo4j_init_littlex.py --uri bolt://localhost:7687 --password '' --seed

# 2. Deploy the FastAPI HTTP wrapper the bench actually talks to (exposes 8080):
cd ../../littleX_neo4j_http && ./deploy.sh

# 3. Run the bench over HTTP (no neo4j Python driver needed in the venv):
cd ../littleX-benchmarks
$PY bench_own_tweets_selectivity.py -u http://localhost:8080 -r 30 \
    --endpoint-prefix "" --auth-scheme bearer-username --warmup 20 --output runs/neo4j_http
```

Column: `server_traversal_median_ms`. This matches the paper's "FastAPI for Neo4j-over-Bolt".

---

## Rendering Fig 5 & Fig 6

`compare.py` (one copy in each of `results/fig5_fan_out_sweep/` and
`results/fig6_selectivity_sweep/`) reads each backend's `results.csv` and plots the figure.
Point its `BASELINES` entries at your fresh `runs/*/results.csv` and **remove the "Jac Adj
List" row** (we no longer use it):

```python
BASELINES = [
    ("Jac GTI+FP",    "runs/jac_fig5/results.csv",     "on_median_ms",              ...),
    ("Neo4j",         "runs/neo4j_http/results.csv",   "server_traversal_median_ms", ...),
    ("PG hand-tuned", "runs/handtuned/results.csv",    "server_traversal_median_ms", ...),
    ("SQLAlchemy",    "runs/sqlalchemy/results.csv",   "server_traversal_median_ms", ...),
]
```

```bash
$PY compare.py        # -> fan_out_sweep.png  /  selectivity_sweep_fanout1000.png
```

---

## Verified reproduction (this machine)

Jac GTI+FP, fresh runs vs. the paper's committed CSVs — **match within run-to-run noise**:

- **Fig 6** (selectivity @ fan_out=1000): `on_median_ms` 1.1 / 2.9 / 3.7 / 7.1 / 10.4 / 17.4 / 26.0 ms
  across 2–75% (paper: 1.2 / 2.0 / 3.7 / 7.0 / 10.9 / 16.5 / 25.4); `off` flat ~440 ms; speedup 397→18×.
- **Fig 5** (fan-out @ 5%): `on_median_ms` 0.51 / 0.54 / 0.68 / 1.02 / 1.20 / 1.63 / 2.01 ms
  for fan-out 50→1000; `off` 24→445 ms (linear); speedup up to 221×.

The non-Jac backends (🟡) follow the procedure above; their sections will be promoted to ✅
once re-verified live.
