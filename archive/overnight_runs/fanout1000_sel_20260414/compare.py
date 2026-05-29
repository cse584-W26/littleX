"""Selectivity sweep at fan_out=1000 — single-session run (2026-04-14)."""

import csv
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(__file__)

BASELINES = [
    ("Jac GTI+FP",         os.path.join(HERE, "jac_filter_pushdown/results.csv"),
     "on_median_ms", "#22c55e", "o"),
    ("Jac Adj List",       os.path.join(HERE, "jac_naive_sam/results.csv"),
     "on_median_ms", "#f59e0b", "x"),
    ("Neo4j",              "/home/savini98/repos/littleX/overnight_runs/neo4j_http_wrapper_20260414/results.csv",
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
        sel = float(r["selectivity_pct"])
        if int(r["fan_out"]) != 1000:
            continue
        d[sel] = float(r.get(col) or 0)
    data[label] = d

SEL = [2.0, 5.0, 10.0, 20.0, 30.0, 50.0, 75.0]

print("| Sel% | " + " | ".join(lbl for lbl, *_ in BASELINES) + " |")
print("|---:|" + "|".join(["---:"] * len(BASELINES)) + "|")
for s in SEL:
    cells = [f"{data.get(lbl, {}).get(s, float('nan')):.2f}" for lbl, *_ in BASELINES]
    print(f"| {s}% | " + " | ".join(cells) + " |")

fig, ax = plt.subplots(figsize=(11, 6.5))
for label, _, _, color, marker in BASELINES:
    ys = [data.get(label, {}).get(s) for s in SEL]
    if any(y is None for y in ys):
        continue
    ax.plot(SEL, ys, marker + "-", color=color, lw=1.5, ms=5, label=label)

ax.set_xlabel("Selectivity (% of fan-out that is own tweets)")
ax.set_ylabel("median_ms (log)")
ax.set_title("Selectivity sweep at fan_out=1000")
ax.set_xticks(SEL)
ax.set_yscale("log")
ax.grid(True, which="both", alpha=0.3)
ax.legend(loc="best", fontsize=9)

footer = ("All non-Jac backends via in-cluster HTTP wrapper (Flask/FastAPI). "
          "Jac: on_median_ms (server-side ms_my_tweets). "
          "SQL/Neo4j HTTP: server_traversal_median_ms (inside-handler wrap).")
fig.text(0.5, 0.005, footer, ha="center", fontsize=8, style="italic", color="#444")
plt.tight_layout(rect=[0, 0.04, 1, 1])
out_png = os.path.join(HERE, "selectivity_sweep_fanout1000.png")
out_pdf = os.path.join(HERE, "selectivity_sweep_fanout1000.pdf")
plt.savefig(out_png, dpi=150)
plt.savefig(out_pdf)
print(f"\nwrote {out_png}")
print(f"wrote {out_pdf}")
