# LittleX — Graph-Native Runtime vs. Conventional Backends (Benchmark Suite)

This repository benchmarks the **Jac graph runtime** (with its topology index + filter
pushdown) against conventional backends — SQLAlchemy/Postgres, hand-tuned Postgres,
Neo4j, and MongoDB — all implementing the **same** social-app API (LittleX).

The full research framing and findings are in [`docs/`](docs/). The headline results —
**12 charts** — are documented chart-by-chart in
[`docs/EVALUATION_ANALYSIS.md`](docs/EVALUATION_ANALYSIS.md) and are fully reproducible
from this repo (see [Reproducing the charts](#reproducing-the-12-report-charts) below).

> **New here? Read in this order:** [`docs/RESEARCH_OVERVIEW.md`](docs/RESEARCH_OVERVIEW.md)
> (thesis & layout) → [`docs/BENCHMARK_SCENARIOS_EXPLAINED.md`](docs/BENCHMARK_SCENARIOS_EXPLAINED.md)
> (vocabulary: fan-out, selectivity, cold/warm) → [`docs/EVALUATION_ANALYSIS.md`](docs/EVALUATION_ANALYSIS.md)
> (the 12 charts + threats to validity).

---

## Repository layout

```
littleX/
├── README.md                      ← you are here (handover guide)
├── docs/                          ← all analysis & writeups
│   ├── RESEARCH_OVERVIEW.md          thesis, layout, key findings
│   ├── EVALUATION_ANALYSIS.md        THE report — Chart 01..12, methodology, validity
│   ├── BENCHMARK_REPORT.md           narrative overview of the benchmarks
│   ├── BENCHMARK_SCENARIOS_EXPLAINED.md   vocabulary + per-scenario primer
│   ├── BENCHMARK_GRAPH_DISCUSSION.md      why the chart shapes look the way they do
│   ├── CROSS_IMPLEMENTATION_ANALYSIS.md   numeric cross-backend comparison
│   └── DEVELOPER_BURDEN_EVALUATION.md     code-effort (DBLOC/SLOC) analysis
│
├── littleX-benchmarks/            ← benchmark HARNESS (run against any backend)
│   ├── run_all.py                   orchestrates the 8 benchmark scripts
│   ├── core.py                      HTTP API wrapper + timers
│   ├── bench_*.py                   individual benchmarks
│   ├── little_x_dataset.json        canonical seed dataset (~5k users, 15k tweets…)
│   ├── generate_comparison_charts_v2.py   ← regenerates all 12 report charts
│   ├── comparison_charts_v2/        the 12 rendered chart PNGs (01..12)
│   ├── Naive_SAM/ New_SAM/ Filter_Pushdown/   per-backend RESULT CSVs (Jac variants)
│   └── Neo4j/                       Neo4j baseline code + result CSVs
│
├── littleX_FULLSTACK/             ← Jac graph reference impl (system under test)
├── littleX_sqlalchemy/            ← Flask + SQLAlchemy/Postgres baseline (+ result CSVs)
├── littleX_postgres_handtuned/    ← Flask + raw psycopg hand-tuned SQL baseline (+ CSVs)
├── littleX_sqlalchemy_jac/        ← Jac wrapper over SQLAlchemy models
├── littleX_mongo/                 ← Flask + MongoDB baseline
├── littleX_neo4j_http/            ← FastAPI HTTP wrapper over Neo4j (latency-fair)
│
└── archive/                       ← superseded/exploratory material (see archive/README.md)
                                      NOT needed to reproduce the report; kept for provenance
```

Not in git (regenerated locally): `.venv/`, `__pycache__/`, `node_modules/`, `.jac/`,
local `*.db`, and the vendored `jaseci-enterprise/` (see `.gitignore`).

---

## The baselines

All backends expose the **same** LittleX API (auth via `Authorization: Bearer <username>`;
walker endpoints `load_feed`, `create_tweet`, `follow_user`, `like_tweet`, `get_profile`,
`import_data`, `clear_data`, …) so one benchmark harness can hit any of them.

| Baseline | Tech | Run locally | K8s deploy |
|---|---|---|---|
| [`littleX_FULLSTACK/`](littleX_FULLSTACK/) | Jac graph runtime (system under test) | `jac start main.jac` | `./deploy.sh` |
| [`littleX_sqlalchemy/`](littleX_sqlalchemy/) | Flask + SQLAlchemy (SQLite dev / Postgres) | `flask --app src run` (or `./run_with_postgres.sh`) | `./deploy_sqlalchemy_k8s.sh` |
| [`littleX_postgres_handtuned/`](littleX_postgres_handtuned/) | Flask + raw psycopg, hand-tuned SQL | — | `./deploy_handtuned_k8s.sh` |
| [`littleX_sqlalchemy_jac/`](littleX_sqlalchemy_jac/) | Jac endpoints over SQLAlchemy models | `jac start main.jac` | `./deploy.sh` |
| [`littleX_mongo/`](littleX_mongo/) | Flask + PyMongo | `flask --app src run` | `k8s/manifest.yaml` |
| [`littleX_neo4j_http/`](littleX_neo4j_http/) | FastAPI HTTP wrapper over Neo4j | — | `./deploy.sh` (Neo4j pod must exist) |
| Neo4j (native) | bolt driver, ports of the Jac benches | see [`littleX-benchmarks/Neo4j/README.md`](littleX-benchmarks/Neo4j/README.md) | `littleX-benchmarks/Neo4j/deploy_neo4j_k8s.sh` |

Each baseline directory has its own `requirements.txt` / `pyproject.toml` / `jac.toml`.

---

## Reproducing the 12 report charts

The 12 charts in [`docs/EVALUATION_ANALYSIS.md`](docs/EVALUATION_ANALYSIS.md) are rendered by
**one script** that reads committed result CSVs — **no servers or re-benchmarking required**:

```bash
cd littleX-benchmarks
python generate_comparison_charts_v2.py     # writes comparison_charts_v2/01..12_*.png
```

It reads from six committed result roots (all present in this repo):

| Source root | Backend(s) |
|---|---|
| `littleX-benchmarks/Naive_SAM/`        | Jac — pre-pushdown |
| `littleX-benchmarks/New_SAM/`          | Jac — post-pushdown (topology index) |
| `littleX-benchmarks/Filter_Pushdown/`  | Jac — filter-pushdown variant |
| `littleX-benchmarks/Neo4j/neo4j_*_results/` | Neo4j |
| `littleX_sqlalchemy/benchmarks/Postgres_K8s_results/` | SQLAlchemy/Postgres |
| `littleX_postgres_handtuned/benchmarks/Postgres_handtuned_K8s_results/` | hand-tuned Postgres |

Chart → source-subdir mapping (each backend root contains these per-benchmark folders):

| Chart | Reads from (subdir under each backend root) |
|---|---|
| 01 Selectivity Sweep, 02 Fan-Out, 10 Extreme | `eval_results_run1/` · `evaluation/` |
| 03 Archetype Sweep                  | `archetype_results/` · `archetypes/` |
| 04 Concurrent RO, 05 Concurrent Mixed | `concurrent_results/` · `concurrent/` |
| 06 Write-Then-Read                  | `write_read_results/` · `write_read/` |
| 07 Graph Ops (6-panel)              | `graph_ops_results/` · `graph_ops/` |
| 08 Search Selectivity               | `search_results/` · `search/` |
| 09 Cache Behavior                   | `cache_results/` · `cache/` |
| 11 Scorecard                        | aggregates all of the above |
| 12 Filter Pushdown                  | `filter_pushdown_results/` · `filter_pushdown/` |

> **Known gap — Chart 12:** `Naive_SAM` and `New_SAM` have no `filter_pushdown_results/`
> CSV, so those two curves are absent from Chart 12. The generator handles this gracefully
> (the chart still renders for the remaining backends). Re-run `bench_filter_pushdown.py`
> against those two Jac builds to fill them in.

### Re-running a benchmark from scratch (optional)

To regenerate the *raw CSVs* (not just the charts), bring up a backend and run the harness:

```bash
# 1) deploy/start a backend (e.g. the Jac system under test)
cd littleX_FULLSTACK && ./deploy.sh            # or: jac start main.jac

# 2) point the harness at it; results land under <tag>/<bench>_results/
cd ../littleX-benchmarks
python run_all.py -u http://localhost:8080 --tag my_run

# 3) move/copy the relevant CSVs into the matching backend result root, then re-render
python generate_comparison_charts_v2.py
```

The seed dataset is `littleX-benchmarks/little_x_dataset.json`, imported via the
`POST /walker/import_data` endpoint (users are created first via `/user/register`).

---

## `archive/`

Everything in [`archive/`](archive/) is **superseded or exploratory** — older chart sets,
timestamped overnight runs, one-off sweeps, and stale planning docs. None of it is required
to reproduce the report; it's retained only for provenance. See
[`archive/README.md`](archive/README.md).
