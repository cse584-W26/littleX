# LittleX — Graph-Native Runtime vs. Conventional Backends (Benchmark Suite)

This repository benchmarks the **Jac graph runtime** (with its topology index + filter
pushdown) against three conventional backends — SQLAlchemy/Postgres, hand-tuned Postgres,
and Neo4j — all implementing the **same** social-app API (LittleX).

**The paper's results are three figures** — Fig 4 (developer burden, LOC/DBLOC), Fig 5
(fan-out sweep @ 5% selectivity), and Fig 6 (selectivity sweep @ fan_out=1000). To
reproduce them **from scratch (deploy each baseline + run the sweeps)**, follow the
step-by-step, gotcha-aware runbook:

### 👉 [`docs/REPRODUCING.md`](docs/REPRODUCING.md) — from-scratch reproduction guide

The full research framing is in [`docs/`](docs/);
[`docs/EVALUATION_ANALYSIS.md`](docs/EVALUATION_ANALYSIS.md) additionally documents an
*exploratory* 12-chart superset (data + generator now under
[`archive/benchmarks_exploratory/`](archive/benchmarks_exploratory/)).

> **New here? Read in this order:** [`docs/RESEARCH_OVERVIEW.md`](docs/RESEARCH_OVERVIEW.md)
> (thesis & layout) → [`docs/BENCHMARK_SCENARIOS_EXPLAINED.md`](docs/BENCHMARK_SCENARIOS_EXPLAINED.md)
> (vocabulary: fan-out, selectivity, cold/warm) → [`docs/EVALUATION_ANALYSIS.md`](docs/EVALUATION_ANALYSIS.md)
> (the 12 charts + threats to validity).

---

## Paper figures

The three result figures from the paper, with their source data. Full data + plot scripts
are in [`results/`](results/); reproduction steps are in [`docs/REPRODUCING.md`](docs/REPRODUCING.md).

### Figure 4 — Developer burden (LOC vs DBLOC)

![Figure 4 — LittleX LOC vs DBLOC by framework](results/fig4_developer_burden/loc_dbloc_refactored.png)

Data (LOC/DBLOC per framework) is defined in
[`results/fig4_developer_burden/plot_loc_dbloc.py`](results/fig4_developer_burden/plot_loc_dbloc.py)
— `SLOC=[135,268,408,379]`, `DBLOC=[30,137,243,257]` for `[Jac, Neo4j, Hand-Tuned PG, SQLAlchemy]`.

### Figure 5 — Fan-out sweep @ 5% selectivity

![Figure 5 — Fan-out sweep at 5% selectivity](results/fig5_fan_out_sweep/fan_out_sweep.png)

Source CSVs:
[Jac GTI+FP](results/fig5_fan_out_sweep/jac_filter_pushdown/results.csv) ·
[Neo4j](results/fig5_fan_out_sweep/neo4j_http/results.csv) ·
[Hand-Tuned PG](results/fig5_fan_out_sweep/pg_handtuned/results.csv) ·
[SQLAlchemy](results/fig5_fan_out_sweep/sqlalchemy_pure/results.csv)

### Figure 6 — Selectivity sweep @ fan_out=1000

![Figure 6 — Selectivity sweep at fan_out=1000](results/fig6_selectivity_sweep/selectivity_sweep_fanout1000.png)

Source CSVs:
[Jac GTI+FP](results/fig6_selectivity_sweep/jac_filter_pushdown/results.csv) ·
[Neo4j](results/fig6_selectivity_sweep/neo4j/neo4j_results.csv) ·
[Hand-Tuned PG](results/fig6_selectivity_sweep/pg_handtuned/results.csv) ·
[SQLAlchemy](results/fig6_selectivity_sweep/sqlalchemy_pure/results.csv)

> Fresh from-scratch reproductions of the Jac GTI+FP curves (matching the committed data
> within run-to-run noise) are in
> [`results/reproduced_jac_20260529/`](results/reproduced_jac_20260529/).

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
├── littleX-benchmarks/            ← benchmark HARNESS (trimmed to the paper's path)
│   ├── core.py                      HTTP API wrapper + timers
│   ├── bench_evaluation.py          Jac Fig 5/6 sweeps (bench_feed walker, GTI on/off)
│   ├── bench_own_tweets_selectivity.py   SQL/Neo4j Fig 5/6 sweeps (load_own_tweets)
│   ├── clear_data.py                state reset helper
│   ├── little_x_dataset.json        canonical seed dataset (only for bulk import / --seed)
│   └── Neo4j/                       Neo4j DB deploy + schema/init (deploy/teardown, k8s/)
│
├── littleX_FULLSTACK/             ← Jac graph reference impl (system under test)
├── littleX_sqlalchemy/            ← Flask + SQLAlchemy/Postgres baseline (+ result CSVs)
├── littleX_postgres_handtuned/    ← Flask + raw psycopg hand-tuned SQL baseline (+ CSVs)
├── littleX_neo4j_http/            ← FastAPI HTTP wrapper over Neo4j (latency-fair)
│
├── results/                      ← the paper's Fig 4/5/6 data + plot scripts (see results/README.md)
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
| [`littleX_neo4j_http/`](littleX_neo4j_http/) | FastAPI HTTP wrapper over Neo4j-over-Bolt (the paper's Neo4j curve) | — | `./deploy.sh` (Neo4j pod must exist) |
| Neo4j DB | the Neo4j 5 pod + schema/init the wrapper talks to | — | `littleX-benchmarks/Neo4j/deploy_neo4j_k8s.sh` |

Each baseline directory has its own `requirements.txt` / `pyproject.toml` / `jac.toml`.

---

## Reproducing the paper's figures

See the step-by-step guide: **[`docs/REPRODUCING.md`](docs/REPRODUCING.md)**.

- **Render the figures from committed data** (no servers): the Fig 4/5/6 data + plot scripts
  live in [`results/`](results/) — e.g. `cd results/fig4_developer_burden && python plot_loc_dbloc.py`,
  or `cd results/fig5_fan_out_sweep && python compare.py`.
- **Re-run a backend from scratch:** deploy it, then run `bench_evaluation.py` (Jac) or
  `bench_own_tweets_selectivity.py` (SQL/Neo4j) from `littleX-benchmarks/` — full commands and
  gotchas in the guide. The Jac GTI+FP path is verified end-to-end.

> The broader **exploratory 12-chart suite** (the other `bench_*.py`, `run_all.py`,
> `generate_comparison_charts*.py`, and the per-backend `Naive_SAM/New_SAM/Filter_Pushdown/…`
> result sets) is **not** part of the paper and has been moved to
> [`archive/benchmarks_exploratory/`](archive/benchmarks_exploratory/).

---

## `archive/`

Everything in [`archive/`](archive/) is **superseded or exploratory** — older chart sets,
timestamped overnight runs, one-off sweeps, and stale planning docs. None of it is required
to reproduce the report; it's retained only for provenance. See
[`archive/README.md`](archive/README.md).
