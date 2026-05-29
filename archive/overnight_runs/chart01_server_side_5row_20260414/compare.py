"""Chart 01 — server-side comparison at fan_out=200 selectivity sweep.

Single-boundary methodology: ms_server = traversal + payload build.
Excludes HTTP framing, wire transport, walker dispatch, and auth
(symmetric exclusions across all five backends).

Baselines (all captured 2026-04-14 in the same minikube cluster):
  - Jac Filter Pushdown     (walker load_own_tweets via bench_own_tweets_selectivity.py)
  - Jac Naive SAM           (same)
  - Neo4j HTTP              (FastAPI handler around collect()-aggregated Cypher)
  - PG hand-tuned           (Flask handler wrapping psycopg execute())
  - SQLAlchemy pure         (Flask handler wrapping db.session.execute())

New SAM dropped from the baseline set.
"""

import csv
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = "/home/savini98/repos/littleX"
FAIR = os.path.join(ROOT, "overnight_runs/20260414_021902")
SQL = os.path.join(ROOT, "overnight_runs/sql_fair_rerun_20260414_loadowntweets")
HERE = os.path.dirname(__file__)

# (label, csv_path, color, marker)
BASELINES = [
    ("Jac Filter Pushdown", os.path.join(FAIR, "jac_filter_pushdown_fair/results.csv"), "#22c55e", "o"),
    ("Jac Naive SAM",       os.path.join(FAIR, "jac_naive_sam_fair/results.csv"),       "#f59e0b", "x"),
    ("Neo4j HTTP",          os.path.join(FAIR, "neo4j_http_aggregated/results.csv"),    "#ef4444", "^"),
    ("PG hand-tuned",       os.path.join(SQL,  "pg_handtuned_fair/results.csv"),        "#3b82f6", "s"),
    ("SQLAlchemy pure",     os.path.join(SQL,  "sqlalchemy_pure_fair/results.csv"),     "#8b5cf6", "D"),
]


def read(path):
    with open(path) as f:
        rows = [l for l in f if l.strip() and not l.lstrip().startswith("#")]
    return list(csv.DictReader(rows))


def ms_server(row):
    t = float(row.get("server_traversal_median_ms") or 0)
    b = float(row.get("server_build_median_ms") or 0)
    return t + b


# Filter to fan_out=200 selectivity sweep (5 points)
SEL_ROWS = [2.0, 5.0, 10.0, 20.0, 50.0]


def pick(rows):
    out = {}
    for r in rows:
        if int(r["fan_out"]) != 200:
            continue
        sel = float(r["selectivity_pct"])
        if any(abs(sel - s) < 0.01 for s in SEL_ROWS):
            out[sel] = ms_server(r)
    return out


data = {}
for label, path, _, _ in BASELINES:
    rows = read(path)
    data[label] = pick(rows)


# ---- Markdown table ----
print("| Selectivity | " + " | ".join(lbl for lbl, _, _, _ in BASELINES) + " |")
print("|---:|" + "|".join(["---:"] * len(BASELINES)) + "|")
for sel in SEL_ROWS:
    cells = [f"{data[lbl].get(sel, float('nan')):.2f}" for lbl, _, _, _ in BASELINES]
    print(f"| {sel}% | " + " | ".join(cells) + " |")


# ---- Plot ----
fig, ax = plt.subplots(figsize=(10, 6))
for label, _, color, marker in BASELINES:
    ys = [data[label].get(s) for s in SEL_ROWS]
    ax.plot(SEL_ROWS, ys, marker + "-", color=color, lw=2, ms=9, label=label)
    for x, y in zip(SEL_ROWS, ys):
        if y is not None:
            ax.annotate(f"{y:.2f}", (x, y), textcoords="offset points",
                        xytext=(0, 8), ha="center", fontsize=8, color=color)

ax.set_xlabel("Selectivity (% of fan-out that is own tweets)")
ax.set_ylabel("Server-side median ms  (traversal + payload build)")
ax.set_title("Chart 01 — Server-side cost of own-tweets retrieval\n"
             "fan_out=200, single boundary across all baselines")
ax.set_xticks(SEL_ROWS)
ax.set_yscale("log")
ax.grid(True, which="both", alpha=0.3)
ax.legend(loc="best", fontsize=9)

footer = ("ms_server = server_traversal_median_ms + server_build_median_ms. "
          "Measured inside the Flask/FastAPI handler or Jac walker, "
          "from query ingress to payload ready for JSON serialization. "
          "All five runs collected in one minikube session, 2026-04-14.")
fig.text(0.5, 0.005, footer, ha="center", fontsize=8, style="italic", color="#444", wrap=True)
plt.tight_layout(rect=[0, 0.04, 1, 1])
out = os.path.join(HERE, "chart01_server_side.png")
plt.savefig(out, dpi=150)
print(f"\nwrote {out}")
