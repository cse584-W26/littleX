# archive/ — superseded & exploratory material

Nothing here is required to reproduce the report
([`../docs/EVALUATION_ANALYSIS.md`](../docs/EVALUATION_ANALYSIS.md), 12 charts). It is kept
only for provenance. The canonical, reproducible results live in `../littleX-benchmarks/`
and the per-baseline `benchmarks/` folders — see the main [`../README.md`](../README.md).

| Path | What it is | Why it's archived |
|---|---|---|
| `overnight_runs/` | 14 timestamped/named benchmark runs (Apr–May 2026), incl. `chart01_baseline_snapshot_*` (with `MANIFEST.md`), `topology_pushdown_ablation_20260526` (with `REPORT.md`), and `CHART01_ANALYSIS.md`. | Exploratory re-runs and ablations. The charts' live inputs come from the per-backend result roots, not these. |
| `combined_charts_v1/` | Older 8-chart set (differently numbered) + `own_tweets_fair_eval/`, `self_tweets_selectivity/`, `developer_burden/` plot scripts. | Superseded by `comparison_charts_v2/` (the report's 12 charts). |
| `benchmarks_comparison_charts_v1/` | Older render output of the v1 chart generator. | Superseded by `littleX-benchmarks/comparison_charts_v2/`. |
| `fullstack_archetype_results/` | Early archetype run (Mar 2026) from `littleX_FULLSTACK/`. | Superseded by the archetype CSVs in the per-backend result roots. |
| `concurrent_results/` | Single stale concurrent run (Mar 2026, 1 row). | Superseded. |
| `archetype_results_empty/` | Empty placeholder dir. | Unused. |
| `BENCHMARK_SCENARIOS_SLIDES.md` | Marp slide-deck version of the scenarios primer. | Prose version kept at `../docs/BENCHMARK_SCENARIOS_EXPLAINED.md`. |
| `OWN_TWEETS_REFACTOR_PLAN.md` | Task plan for the `load_own_tweets` endpoint. | Planning doc, work since done. |

> If a future analysis needs the ablation study or the developer-burden charts, lift the
> relevant subfolder back out of `archive/` — the data and plot scripts are intact.
