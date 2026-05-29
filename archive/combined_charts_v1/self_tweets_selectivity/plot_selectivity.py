"""Self-tweets selectivity sweep at fan_out=200.

Jac naive SAM indexing vs Jac filter pushdown vs PG hand-tuned.
Naive SAM = main branch topology index (visits each SAM bucket entry,
  evaluates type predicate in Python).
Filter Pushdown = filter_pushdown jaseci branch (type predicate lowered
  into storage layer, only matching nodes materialized).
"""
import csv, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = "/home/savini98/repos/littleX"
NAIVE = os.path.join(ROOT, "littleX-benchmarks/Naive_SAM/eval_results_run1/results.csv")
FP    = os.path.join(ROOT, "littleX-benchmarks/Filter_Pushdown/eval_results_run1/results.csv")
PG    = os.path.join(ROOT, "littleX_postgres_handtuned/benchmarks/Postgres_handtuned_K8s_results/selectivity_own_tweets/results.csv")

def read(path):
    with open(path) as f:
        return list(csv.DictReader(f))

def sweep(rows, col):
    rows = [r for r in rows if float(r["fan_out"]) == 200]
    rows.sort(key=lambda r: float(r["selectivity_pct"]))
    return ([float(r["selectivity_pct"]) for r in rows],
            [float(r[col]) for r in rows])

naive_x, naive_y = sweep(read(NAIVE), "on_median_ms")
fp_x,    fp_y    = sweep(read(FP),    "on_median_ms")
pg_x,    pg_y    = sweep(read(PG),    "median_ms")

fig, ax = plt.subplots(figsize=(10, 6))
ax.plot(naive_x, naive_y, "x-", color="#f59e0b", lw=2, ms=10, label="Jac naive SAM indexing")
ax.plot(fp_x,    fp_y,    "o-", color="#22c55e", lw=2, ms=9,  label="Jac filter pushdown")
ax.plot(pg_x,    pg_y,    "s-", color="#3b82f6", lw=2, ms=9,  label="PG hand-tuned (index-only scan)")

for x, y in zip(naive_x, naive_y):
    ax.annotate(f"{y:.1f}", (x, y), textcoords="offset points", xytext=(0, 8),
                ha="center", fontsize=8, color="#92400e")
for x, y in zip(fp_x, fp_y):
    ax.annotate(f"{y:.2f}", (x, y), textcoords="offset points", xytext=(0, -14),
                ha="center", fontsize=8, color="#166534")
for x, y in zip(pg_x, pg_y):
    ax.annotate(f"{y:.2f}", (x, y), textcoords="offset points", xytext=(0, 8),
                ha="center", fontsize=8, color="#1e40af")

ax.set_xlabel("Selectivity (% of fan-out that is own tweets)")
ax.set_ylabel("Median latency (ms)  [log scale]")
ax.set_title("Self-tweets selectivity sweep  —  fan_out = 200\n"
             "Jac naive indexing vs Jac filter pushdown vs PG hand-tuned")
ax.set_yscale("log")
ax.set_xticks([2, 5, 10, 20, 50])
ax.grid(True, which="both", alpha=0.3)
ax.legend(loc="upper left")

footnote = ("Noise edges: Jac=Member->Channel, PG=Follows (schema has no channels). "
            "All backends return fully materialized tweet records. "
            "Deployed in same K8s cluster (port-forward path).")
fig.text(0.5, 0.01, footnote, ha="center", fontsize=8, style="italic", color="#555")

out = os.path.join(os.path.dirname(__file__), "jac_naive_vs_fp_vs_pg.png")
plt.tight_layout(rect=[0, 0.04, 1, 1])
plt.savefig(out, dpi=150)
print(f"wrote {out}")

print(f"\n{'sel%':>5} {'Naive SAM':>11} {'FP':>8} {'PG':>8}  "
      f"{'Naive/FP':>9} {'FP/PG':>7}")
for s, n, f in zip(naive_x, naive_y, fp_y):
    p = dict(zip(pg_x, pg_y)).get(s)
    print(f"{s:>5.0f} {n:>11.2f} {f:>8.2f} {p:>8.2f}  "
          f"{n/f:>8.2f}x {f/p:>6.2f}x")
