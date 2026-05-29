# results/ — the paper's figures, data, and how to regenerate them

These are the **canonical result artifacts** for the three figures in the paper
*"The Database Is the Language"*. Each figure has its source CSVs (per backend) and the
plot script that renders it. To regenerate from scratch (deploy backends + run sweeps), see
[`../docs/REPRODUCING.md`](../docs/REPRODUCING.md).

| Figure | Folder | Plot script | Rendered output |
|---|---|---|---|
| **Fig 4** — Developer burden (LOC/DBLOC) | [`fig4_developer_burden/`](fig4_developer_burden/) | `plot_loc_dbloc.py` | `loc_dbloc_refactored.png/.pdf` |
| **Fig 5** — Fan-out sweep @ 5% selectivity | [`fig5_fan_out_sweep/`](fig5_fan_out_sweep/) | `compare.py` | `fan_out_sweep.png/.pdf` |
| **Fig 6** — Selectivity sweep @ fan_out=1000 | [`fig6_selectivity_sweep/`](fig6_selectivity_sweep/) | `compare.py` | `selectivity_sweep_fanout1000.png/.pdf` |

`FIG5_FIG6_ANALYSIS.md` is the written analysis of Fig 5 & Fig 6.

Each `fig5_*/` and `fig6_*/` folder holds one `results.csv` per backend
(`jac_filter_pushdown/`, `neo4j_http/`, `pg_handtuned/`, `sqlalchemy_pure/`, …). The Jac
curve uses column `on_median_ms`; the SQL/Neo4j curves use `server_traversal_median_ms`.

> **Note on curves:** the committed `compare.py` still plots a "Jac Adj List" line from
> `jac_naive_sam/`. The current paper scope uses **4 curves** (Jac GTI+FP, Neo4j,
> Hand-Tuned PG, SQLAlchemy) — drop the Adj List entry from `compare.py`'s `BASELINES` when
> re-rendering.

## reproduced_jac_20260529/

Fresh **from-scratch reproduction** of the Jac GTI+FP curves (deployed the `filter_pushdown`
build on minikube, ran `bench_evaluation.py` with 30 trials, 2026-05-29). These match the
committed `fig5_*/jac_filter_pushdown` and `fig6_*/jac_filter_pushdown` data within
run-to-run noise — see [`../docs/REPRODUCING.md`](../docs/REPRODUCING.md) for the side-by-side
numbers. The other three backends were not re-run in this round.
