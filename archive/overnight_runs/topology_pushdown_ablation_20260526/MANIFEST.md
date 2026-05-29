# Topology + Pushdown Ablation Snapshot — 2026-05-26

Snapshot of the ablation study that measured the contribution of each
capability in the new `jaclang` planner (topology index + `MongoBackend`
pushdown caps `type_pushdown` / `field_pushdown` / `id_in` / `slice`) on
the LittleX feed workload, against jaclang `main` after the topology index
integration landed upstream.

## Read this first

[results/REPORT.md](results/REPORT.md) — full per-phase tables, per-ablation
interpretation, and the "next feature to implement" recommendation.

Headline result: at fanout=500 the topology index is worth **+92%** wall-clock,
the other three capabilities are within **3%** of baseline on this workload
because the bench traversals are type-only + unsliced, and **Mongo
per-document decode is ~96% of every `bench_feed` call** —
[results/baseline_phases_fanout_500_sel_5pct.png](results/baseline_phases_fanout_500_sel_5pct.png).

## What's in this snapshot

```
results/
  REPORT.md                     full narrative report + per-workload tables
  aggregate.csv                 per-(branch, workload) medians + p95
  ablation-00-baseline.csv      raw 30-trial CSV per branch
  ablation-01-no-slice.csv
  ablation-02-no-field.csv
  ablation-03-no-idin.csv
  ablation-04-no-topo.csv
  ablation-05-all-off.csv
  ablation-N2-OFF.csv           in-process (no jac-scale, no Mongo)
  ablation-N2-ON.csv
  ablation-N3-fast-deserialize.csv   HTTP path, fast-path archetype deserializer
  baseline_stacked.png          baseline scaling 100 → 500 fanout
  baseline_phases_fanout_*.png  baseline horizontal breakdown per workload
  baseline_vs_n3_stacked.png    head-to-head baseline vs N3 across workloads
  baseline_vs_n3_phases_*.png   head-to-head per-phase deltas per workload
  breakdown_fanout_*.png        all-9-ablations comparison per workload
scripts/
  bench_app.jac                 LittleX-shaped workload over jac-scale HTTP
  bench_inproc.jac              same workload pure-in-process (for N2)
  jac.toml                      jac-scale config pointing at local Mongo
  run_bench.py                  HTTP driver: warmup + 30 trials per workload
  run_one_ablation.sh           server lifecycle + Mongo db drop wrapper
  run_all_ablations.sh          master script — runs ablations 00..05
  run_inproc_n2.sh              master script — runs N2 OFF + ON in-process
  aggregate.py                  loads all CSVs → aggregate.csv + REPORT.md
  plot_baseline.py              baseline-only chart variants
  plot_baseline_vs_n3.py        head-to-head baseline vs N3 charts
```

## Runtime side — jaseci branches measured

The actual runtime code (the `phase_timer` module, the 9 instrumentation
sites, and the per-branch capability edits) lives on
`github.com/cse584-W26/jaseci`, in worktree-style branches off
`ablation-base`. The CSVs in this snapshot were produced against the
following commits:

| ablation | jaseci branch | HEAD | what changed vs ablation-base |
|---|---|---|---|
| 00 | `ablation-base` | `db0bcd82c` | baseline — upstream main + phase_timer + bench harness |
| 01 | `ablation-01-no-slice` | `4802869db` | drop `'slice'` from `MongoBackend.capabilities()` |
| 02 | `ablation-02-no-field` | `849108a93` | drop `'field_pushdown'` |
| 03 | `ablation-03-no-idin` | `94c774e8c` | drop `'id_in'` |
| 04 | `ablation-base` (re-used) | `db0bcd82c` | same binary as 00, run with `JAC_TOPOLOGY_INDEX=0` |
| 05 | `ablation-05-all-off` | `3f7546e21` | `MongoBackend.capabilities()` returns `set()` + `JAC_TOPOLOGY_INDEX=0` |
| N2 | `ablation-N2-inmem-field` | `f048db3bf` | `VolatileMemory` declares the 4-cap set + implements `execute_plan` |
| N3 | `ablation-N3-fast-deserialize` | `93f03109a` | Cached typed fast-path in `Serializer._deserialize_archetype` (`_FAST_PATH_CACHE` keyed by class — skips `get_type_hints` + `coerce` per anchor for primitive fields) |

The shared instrumentation commit on `ablation-base`:

| sha | summary |
|---|---|
| `b39375187` | `feat(runtimelib): per-phase timer for query/fetch pipeline` |
| `a33795c2f` | `ablation-bench: LittleX-shaped workload + Python driver` |
| `b08960bd5` | `ablation-bench: bump walker timeouts; tolerate trial failures` |
| `e6c67543a` | `ablation-bench: cap default sweep at fanout=500` |
| `db0bcd82c` | `ablation: aggregator + final REPORT + all per-branch CSVs` |

## How to reproduce

```bash
# 1. Spin up Mongo
docker run -d --name ablation-mongo -p 127.0.0.1:27017:27017 mongo:7

# 2. Make sure the env exists with jaclang + jac-scale[data] editable
#    from one of the ablation worktrees (any of them works for the env):
#    pip install -e ~/repos/jaseci/jac
#    pip install -e '~/repos/jaseci/jac-scale[data]' testcontainers

# 3. Run all 6 HTTP ablations + the N2 in-process pair
bash scripts/run_all_ablations.sh
bash scripts/run_inproc_n2.sh

# 4. Re-aggregate + plot
python scripts/aggregate.py
python scripts/plot_baseline.py
```

`run_all_ablations.sh` and `run_inproc_n2.sh` hard-code the jaseci worktree
paths under `/home/savini98/repos/jaseci/worktrees/...`; adjust the `BASE`
variable at the top of each before running elsewhere.

## Methodology

- **Workload**: LittleX-shaped graph — `Profile --[Post]--> Tweet`
  + `Profile --[Follow]--> Profile`. The bench builds it via the
  `populate` walker (not bulk-insert), so populate is slow at fan_out=500
  (~38s) but the measured `bench_feed` trials use a pre-built graph.
- **`bench_feed`** runs three traversals per call: own tweets, followed
  tweets (2-hop), and (in-process only) `[me-->[?:Tweet, likes > 80]]`
  to exercise field_pushdown. Each trial calls `phase_timer.reset()` +
  `snapshot()` so phase totals are per-request, not cumulative.
- **Trials per workload**: 5 warmup + 30 measured. Mongo db is dropped
  between ablations to ensure a clean baseline.
- **Workload sweep**: fanout 100 / 200 / 500 at 5% own-tweet selectivity.
  Fanout=1000 is intentionally omitted (walker-driven populate takes >2 min
  at that size; a separate sweep with a batched populate path is the right
  fix).
- **Reported numbers**: median ms_total across the 30 measured trials per
  workload, plus per-phase median total_ms from the in-process accumulator.
