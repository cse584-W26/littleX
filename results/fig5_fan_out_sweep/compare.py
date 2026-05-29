"""Fan-out sweep @ ~5% selectivity — single-session rerun.

7 fan_out points (50, 100, 200, 400, 500, 750, 1000) per backend, all
collected within one bench invocation per pod (no teardown mid-sweep)
to remove the cross-deploy variance the multi-session data showed.

Methodology (matches sql_vs_jac_comparison.png):
  - Jac: on_median_ms = ms_my_tweets from bench_feed walker (server-side)
  - SQL: server_traversal_median_ms (wrap around SQL execute() in handler)
  - Neo4j: neo4j_median_ms = wall-clock around session.run().consume()
"""

import csv
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = "/home/savini98/repos/littleX"
HERE = os.path.dirname(__file__)

BASELINES = [
    ("Jac GTI+FP",         os.path.join(HERE, "jac_filter_pushdown/results.csv"),
     "on_median_ms", "#22c55e", "o"),
    ("Jac Adj List",       os.path.join(HERE, "jac_naive_sam/results.csv"),
     "on_median_ms", "#f59e0b", "x"),
    ("Neo4j",              os.path.join(HERE, "neo4j_http/results.csv"),
     "server_traversal_median_ms", "#ef4444", "^"),
    ("PG hand-tuned",      os.path.join(HERE, "pg_handtuned/results.csv"),
     "server_traversal_median_ms", "#3b82f6", "s"),
    ("SQLAlchemy",         os.path.join(HERE, "sqlalchemy_pure/results.csv"),
     "server_traversal_median_ms", "#8b5cf6", "D"),
]


def read(path):
    with open(path) as f:
        rows = [l for l in f if l.strip() and not l.lstrip().startswith("#")]
    return list(csv.DictReader(rows))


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

FAN_CONFIGS = [
    (50,   3,   47),
    (100,  5,   95),
    (200,  10,  190),
    (400,  20,  380),
    (500,  25,  475),
    (750,  38,  712),
    (1000, 50,  950),
]

print("== Fan-out sweep @ ~5% selectivity (single-session) ==")
print("| fan_out | " + " | ".join(lbl for lbl, *_ in BASELINES) + " |")
print("|---:|" + "|".join(["---:"] * len(BASELINES)) + "|")
for fo, nt, nc in FAN_CONFIGS:
    cells = []
    for lbl, *_ in BASELINES:
        v = data.get(lbl, {}).get((fo, nt, nc))
        cells.append(f"{v:.2f}" if v is not None else "  —  ")
    print(f"| {fo} | " + " | ".join(cells) + " |")

fig, ax = plt.subplots(figsize=(11, 6.5))
xs = [c[0] for c in FAN_CONFIGS]
for label, _, _, color, marker in BASELINES:
    ys = [data.get(label, {}).get((c[0], c[1], c[2])) for c in FAN_CONFIGS]
    if any(y is None for y in ys):
        continue
    ax.plot(xs, ys, marker + "-", color=color, lw=1.5, ms=5, label=label)

ax.set_xlabel("Fan-out")
ax.set_ylabel("median_ms (log)")
ax.set_title("Fan-out sweep at 5% selectivity")
ax.set_xticks(xs)
ax.set_yscale("log")
ax.grid(True, which="both", alpha=0.3)
ax.legend(loc="best", fontsize=9)

footer = ("All non-Jac backends via in-cluster HTTP wrapper (Flask/FastAPI). "
          "Jac: on_median_ms. SQL/Neo4j HTTP: server_traversal_median_ms (inside-handler wrap).")
fig.text(0.5, 0.005, footer, ha="center", fontsize=8, style="italic", color="#444")
plt.tight_layout(rect=[0, 0.04, 1, 1])
out_png = os.path.join(HERE, "fan_out_sweep.png")
out_pdf = os.path.join(HERE, "fan_out_sweep.pdf")
plt.savefig(out_png, dpi=150)
plt.savefig(out_pdf)
print(f"\nwrote {out_png}")
print(f"wrote {out_pdf}")
