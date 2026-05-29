"""Chart 01 — two-panel sweep: selectivity (fan_out=200) + fan-out (~5% sel).

All five baselines re-run 2026-04-14 in a single session against the same
minikube cluster. Same 11-row CONFIGS list per backend; first 7 rows are
the selectivity sweep at fan_out=200, last 4 + the row at fan_out=200/5%
form the fan-out sweep at ~5%.

Methodology mirrors the snapshot's sql_vs_jac_comparison.png:
  - Jac: on_median_ms (= ms_my_tweets from bench_feed walker, server-side)
  - SQL: server_traversal_median_ms (wrap around SQL execute() inside handler)
  - Neo4j: neo4j_median_ms (wall-clock around session.run().consume(), bolt client)
"""

import csv
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = "/home/savini98/repos/littleX"
EXT = os.path.join(ROOT, "overnight_runs/chart01_extended_sel_20260414")
HERE = os.path.dirname(__file__)

BASELINES = [
    ("Jac Enhanced AM+FP", os.path.join(EXT, "jac_filter_pushdown/results.csv"),
     "on_median_ms", "#22c55e", "o"),
    ("Jac Naive AM",       os.path.join(EXT, "jac_naive_sam/results.csv"),
     "on_median_ms", "#f59e0b", "x"),
    ("Neo4j (HTTP)",       os.path.join(ROOT, "overnight_runs/neo4j_http_wrapper_20260414/results.csv"),
     "server_traversal_median_ms", "#ef4444", "^"),
    ("PG hand-tuned",      os.path.join(EXT, "pg_handtuned/results.csv"),
     "server_traversal_median_ms", "#3b82f6", "s"),
    ("SQLAlchemy",         os.path.join(EXT, "sqlalchemy_pure/results.csv"),
     "server_traversal_median_ms", "#8b5cf6", "D"),
]


def read(path):
    with open(path) as f:
        rows = [l for l in f if l.strip() and not l.lstrip().startswith("#")]
    return list(csv.DictReader(rows))


# Build per-backend lookup keyed by (fan_out, n_tweets, n_channels)
data = {}
for label, path, col, _, _ in BASELINES:
    if not os.path.exists(path):
        print(f"missing: {path}")
        continue
    rows = read(path)
    d = {}
    for r in rows:
        key = (int(r["fan_out"]), int(r["n_tweets"]), int(r["n_channels"]))
        d[key] = float(r.get(col) or 0)
    data[label] = d

# Selectivity panel: fan_out=200, sel ∈ {2,5,10,20,30,50,75}
SEL_CONFIGS = [
    (200, 4,   196, 2.0),
    (200, 10,  190, 5.0),
    (200, 20,  180, 10.0),
    (200, 40,  160, 20.0),
    (200, 60,  140, 30.0),
    (200, 100, 100, 50.0),
    (200, 150,  50, 75.0),
]

# Fan-out panel: ~5% selectivity, fan_out ∈ {50,100,200,400,500,750,1000}
FAN_CONFIGS = [
    (50,   3,   47),
    (100,  5,   95),
    (200,  10,  190),
    (400,  20,  380),
    (500,  25,  475),
    (750,  38,  712),
    (1000, 50,  950),
]

print("== Selectivity sweep @ fan_out=200 ==")
print("| Sel% | " + " | ".join(lbl for lbl, *_ in BASELINES) + " |")
print("|---:|" + "|".join(["---:"] * len(BASELINES)) + "|")
for fo, nt, nc, sel in SEL_CONFIGS:
    cells = []
    for lbl, *_ in BASELINES:
        v = data.get(lbl, {}).get((fo, nt, nc))
        cells.append(f"{v:.2f}" if v is not None else "  —  ")
    print(f"| {sel}% | " + " | ".join(cells) + " |")

print("\n== Fan-out sweep @ ~5% selectivity ==")
print("| fan_out | " + " | ".join(lbl for lbl, *_ in BASELINES) + " |")
print("|---:|" + "|".join(["---:"] * len(BASELINES)) + "|")
for fo, nt, nc in FAN_CONFIGS:
    cells = []
    for lbl, *_ in BASELINES:
        v = data.get(lbl, {}).get((fo, nt, nc))
        cells.append(f"{v:.2f}" if v is not None else "  —  ")
    print(f"| {fo} | " + " | ".join(cells) + " |")


# Two-panel plot
fig, (axA, axB) = plt.subplots(1, 2, figsize=(16, 6))

# Panel A — selectivity sweep
xs_A = [c[3] for c in SEL_CONFIGS]
for label, _, _, color, marker in BASELINES:
    ys = [data.get(label, {}).get((c[0], c[1], c[2])) for c in SEL_CONFIGS]
    if any(y is None for y in ys):
        continue
    axA.plot(xs_A, ys, marker + "-", color=color, lw=1.5, ms=5, label=label)

axA.set_xlabel("Selectivity (%)")
axA.set_ylabel("median_ms (log)")
axA.set_title("Selectivity sweep @ fan_out=200")
axA.set_xticks(xs_A)
axA.set_yscale("log")
axA.grid(True, which="both", alpha=0.3)
axA.legend(loc="best", fontsize=9)

# Panel B — fan-out sweep
xs_B = [c[0] for c in FAN_CONFIGS]
for label, _, _, color, marker in BASELINES:
    ys = [data.get(label, {}).get((c[0], c[1], c[2])) for c in FAN_CONFIGS]
    if any(y is None for y in ys):
        continue
    axB.plot(xs_B, ys, marker + "-", color=color, lw=1.5, ms=5, label=label)

axB.set_xlabel("Fan-out")
axB.set_ylabel("median_ms (log)")
axB.set_title("Fan-out sweep @ ~5% selectivity")
axB.set_xticks(xs_B)
axB.set_yscale("log")
axB.grid(True, which="both", alpha=0.3)
axB.legend(loc="best", fontsize=9)

footer = ("All non-Jac backends served via an in-cluster HTTP wrapper "
          "(Flask for PG/SQLAlchemy, FastAPI for Neo4j-over-bolt). "
          "Jac: on_median_ms (server-side ms_my_tweets). "
          "SQL/Neo4j HTTP: server_traversal_median_ms (wrap inside handler "
          "around db call). Apples-to-apples per-handler measurement.")
fig.text(0.5, 0.005, footer, ha="center", fontsize=8, style="italic", color="#444", wrap=True)
plt.tight_layout(rect=[0, 0.04, 1, 1])
out = os.path.join(HERE, "chart01_two_panel.png")
plt.savefig(out, dpi=150)
print(f"\nwrote {out}")
