# Topology + Pushdown Ablation Report

_LittleX-shaped feed workload (own tweets + followed tweets), 30 measured trials per workload after 5 warmup, phase data captured by `jaclang.runtimelib.phase_timer`._

## End-to-end median per workload (ms)

| branch | fanout_100_sel_5pct | fanout_200_sel_5pct | fanout_500_sel_5pct |
|---|---:|---:|---:|
| ablation-00-baseline | 114.31 | 221.74 | 589.89 |
| ablation-01-no-slice | 110.81 | 226.99 | 585.71 |
| ablation-02-no-field | 110.82 | 223.94 | 581.70 |
| ablation-03-no-idin | 114.10 | 223.06 | 608.52 |
| ablation-04-no-topo | 241.46 | 454.26 | 1130.09 |
| ablation-05-all-off | 237.39 | 462.91 | 1178.01 |
| ablation-N2-OFF | 4.54 | 10.47 | 27.20 |
| ablation-N2-ON | 4.37 | 10.68 | 51.71 |
| ablation-N3-fast-deserialize | 113.32 | 220.42 | 645.75 |

## Phase breakdown @ fanout_100_sel_5pct (median ms across 30 trials)

| phase | 00-baseline | 01-no-slice | 02-no-field | 03-no-idin | 04-no-topo | 05-all-off | N2-OFF | N2-ON | N3-fast-deserialize |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| topo lookup | 0.121 | 0.118 | 0.118 | 0.120 | — | — | 0.097 | 0.096 | 0.120 |
| topo ordered | 0.022 | 0.022 | 0.021 | 0.022 | — | — | 0.021 | 0.020 | 0.022 |
| materialize | 2.312 | 2.340 | 2.271 | 2.368 | — | — | 0.067 | 0.065 | 2.318 |
| post-filter | 0.003 | 0.003 | 0.002 | 0.003 | — | — | 0.038 | 0.038 | 0.003 |
| strategy.pushdown | 106.719 | 103.235 | 103.487 | 106.396 | — | — | — | — | 105.535 |
| mongo find (push) | 0.019 | 0.019 | 0.018 | 0.019 | — | — | — | — | 0.019 |
| mongo decode (push) | 101.072 | 97.779 | 98.252 | 100.892 | — | — | — | — | 100.184 |
| mongo find (batch) | 0.011 | 0.013 | 0.011 | 0.011 | 0.084 | 0.070 | — | — | 0.012 |
| mongo decode (batch) | 1.762 | 1.713 | 1.708 | 1.761 | 214.520 | 212.634 | — | — | 1.753 |
| **ms_total (median)** | 114.31 | 110.81 | 110.82 | 114.10 | 241.46 | 237.39 | 4.54 | 4.37 | 113.32 |

## Phase breakdown @ fanout_200_sel_5pct (median ms across 30 trials)

| phase | 00-baseline | 01-no-slice | 02-no-field | 03-no-idin | 04-no-topo | 05-all-off | N2-OFF | N2-ON | N3-fast-deserialize |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| topo lookup | 0.222 | 0.228 | 0.226 | 0.222 | — | — | 0.182 | 0.182 | 0.219 |
| topo ordered | 0.041 | 0.042 | 0.040 | 0.041 | — | — | 0.038 | 0.038 | 0.041 |
| materialize | 4.055 | 4.155 | 4.087 | 4.049 | — | — | 0.131 | 0.134 | 4.089 |
| post-filter | 0.004 | 0.004 | 0.004 | 0.004 | — | — | 0.077 | 0.076 | 0.004 |
| strategy.pushdown | 204.314 | 210.762 | 204.888 | 203.791 | — | — | — | — | 204.422 |
| mongo find (push) | 0.022 | 0.022 | 0.022 | 0.021 | — | — | — | — | 0.022 |
| mongo decode (push) | 194.552 | 200.789 | 194.851 | 193.960 | — | — | — | — | 194.740 |
| mongo find (batch) | 0.014 | 0.015 | 0.015 | 0.015 | 0.078 | 0.081 | — | — | 0.016 |
| mongo decode (batch) | 3.371 | 3.450 | 3.391 | 3.365 | 408.381 | 416.657 | — | — | 3.356 |
| **ms_total (median)** | 221.74 | 226.99 | 223.94 | 223.06 | 454.26 | 462.91 | 10.47 | 10.68 | 220.42 |

## Phase breakdown @ fanout_500_sel_5pct (median ms across 30 trials)

| phase | 00-baseline | 01-no-slice | 02-no-field | 03-no-idin | 04-no-topo | 05-all-off | N2-OFF | N2-ON | N3-fast-deserialize |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| topo lookup | 0.529 | 0.513 | 0.512 | 0.533 | — | — | 0.415 | 0.418 | 0.512 |
| topo ordered | 0.090 | 0.089 | 0.088 | 0.093 | — | — | 0.083 | 0.085 | 0.091 |
| materialize | 9.510 | 9.334 | 9.413 | 9.617 | — | — | 0.368 | 0.387 | 9.370 |
| post-filter | 0.008 | 0.008 | 0.008 | 0.008 | — | — | 0.210 | 0.248 | 0.008 |
| strategy.pushdown | 519.334 | 509.034 | 506.040 | 529.252 | — | — | — | — | 506.242 |
| mongo find (push) | 0.029 | 0.027 | 0.029 | 0.035 | — | — | — | — | 0.026 |
| mongo decode (push) | 497.086 | 486.366 | 483.122 | 506.357 | — | — | — | — | 484.457 |
| mongo find (batch) | 0.017 | 0.017 | 0.018 | 0.019 | 0.091 | 0.094 | — | — | 0.019 |
| mongo decode (batch) | 8.410 | 8.299 | 8.378 | 8.572 | 1021.055 | 1050.209 | — | — | 8.319 |
| **ms_total (median)** | 589.89 | 585.71 | 581.70 | 608.52 | 1130.09 | 1178.01 | 27.20 | 51.71 | 645.75 |

## Findings (vs `ablation-00-baseline` at `fanout_500_sel_5pct`)

- **ablation-01-no-slice**: 585.71 ms (-4.18 ms, -0.7%)
- **ablation-02-no-field**: 581.70 ms (-8.18 ms, -1.4%)
- **ablation-03-no-idin**: 608.52 ms (+18.63 ms, +3.2%)
- **ablation-04-no-topo**: 1130.09 ms (+540.20 ms, +91.6%)
- **ablation-05-all-off**: 1178.01 ms (+588.12 ms, +99.7%)
- **ablation-N2-OFF**: 27.20 ms (-562.69 ms, -95.4%)
- **ablation-N2-ON**: 51.71 ms (-538.18 ms, -91.2%)
- **ablation-N3-fast-deserialize**: 645.75 ms (+55.86 ms, +9.5%)

## Phase legend

| phase | what it measures |
|---|---|
| topo lookup | `TopologyIndex.resolve_chain` — pure dict lookup on SAM |
| topo ordered | `TopologyIndex.resolve_chain_ordered` — single-hop walk in edge-insertion order |
| materialize | floor: `mem.batch_get(ids)` — bulk anchor materialization |
| post-filter | floor: Python predicate loop above the materialized result |
| strategy.pushdown | full backend `execute_plan` — Mongo native filter+cursor iter |
| mongo find (push) | `MongoBackend.execute_plan` — `collection.find(filter)` setup |
| mongo decode (push) | `MongoBackend.execute_plan` — per-doc deserialize loop |
| mongo find (batch) | `MongoBackend.batch_get` — `_id $in` find |
| mongo decode (batch) | `MongoBackend.batch_get` — per-doc deserialize loop |