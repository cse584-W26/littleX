"""Re-run of the fan_out=200 own-tweets fair eval with *correct* endpoints.

v2 differs from plot_fair_eval.py only in where the PG hand-tuned and
SQLAlchemy pure CSVs come from: the rerun dir under
overnight_runs/sql_fair_rerun_20260414_loadowntweets/, produced after
load_own_tweets + create_channel were added to both Flask baselines.
The Jac and Neo4j CSVs are reused unchanged from the 20260414_021902 run.
"""

import csv
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = "/home/savini98/repos/littleX"
OLD_ROOT = os.path.join(ROOT, "overnight_runs/20260414_021902")
NEW_ROOT = os.path.join(ROOT, "overnight_runs/sql_fair_rerun_20260414_loadowntweets")
HERE = os.path.dirname(__file__)
OUT_DIR = os.path.join(HERE, "v2_loadowntweets")
os.makedirs(OUT_DIR, exist_ok=True)

# (label, absolute_csv_path, color, marker)
BASELINES = [
    ("Jac Filter Pushdown", os.path.join(OLD_ROOT, "jac_filter_pushdown_fair/results.csv"), "#22c55e", "o"),
    ("Jac Naive SAM",       os.path.join(OLD_ROOT, "jac_naive_sam_fair/results.csv"),       "#f59e0b", "x"),
    ("PG hand-tuned",       os.path.join(NEW_ROOT, "pg_handtuned_fair/results.csv"),        "#3b82f6", "s"),
    ("SQLAlchemy pure",     os.path.join(NEW_ROOT, "sqlalchemy_pure_fair/results.csv"),     "#8b5cf6", "D"),
    ("Neo4j HTTP",          os.path.join(OLD_ROOT, "neo4j_http_aggregated/results.csv"),    "#ef4444", "^"),
]


def read(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def series(rows, col):
    rows = sorted(rows, key=lambda r: float(r["selectivity_pct"]))
    xs = [float(r["selectivity_pct"]) for r in rows]
    ys = [float(r[col]) for r in rows]
    return xs, ys


def plot_panel(ax, col, title, ylabel, log_y, annotate_fmt):
    for label, path, color, marker in BASELINES:
        if not os.path.exists(path):
            print(f"missing: {path}")
            continue
        rows = read(path)
        if col not in rows[0]:
            print(f"  {label}: no '{col}' column (skipping)")
            continue
        xs, ys = series(rows, col)
        ax.plot(xs, ys, marker + "-", color=color, lw=2, ms=8, label=label)
        for x, y in zip(xs, ys):
            ax.annotate(annotate_fmt.format(y), (x, y),
                        textcoords="offset points", xytext=(0, 8),
                        ha="center", fontsize=7, color=color)
    ax.set_xlabel("Selectivity (% of fan-out that is own tweets)")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    if log_y:
        ax.set_yscale("log")
    ax.set_xticks([2, 5, 10, 20, 50])
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="best", fontsize=9)


fig, (axA, axB) = plt.subplots(1, 2, figsize=(16, 6))
plot_panel(axA, "server_traversal_median_ms",
           "Panel A — Engine-only traversal (server-timed)\n"
           "fan_out=200 own-tweets, fair eval (v2: correct load_own_tweets)",
           "Server traversal median (ms)", False, "{:.2f}")
plot_panel(axB, "median_ms",
           "Panel B — End-to-end HTTP round trip (client-timed)\n"
           "fan_out=200 own-tweets, fair eval (v2)",
           "Client median (ms)  [log scale]", True, "{:.1f}")

footnote = (
    "v2 rerun: PG hand-tuned and SQLAlchemy pure now serve a real "
    "/walker/load_own_tweets endpoint (tweets WHERE author_id=me). Prior "
    "run hit a fallback path that effectively measured load_feed. "
    "Jac / Neo4j CSVs unchanged from 20260414_021902."
)
fig.text(0.5, 0.005, footnote, ha="center", fontsize=8, style="italic", color="#444", wrap=True)
plt.tight_layout(rect=[0, 0.05, 1, 1])
out = os.path.join(OUT_DIR, "fair_eval_two_panel.png")
plt.savefig(out, dpi=150)
print(f"wrote {out}")

fig2, ax = plt.subplots(figsize=(10, 6))
plot_panel(ax, "server_traversal_median_ms",
           "Engine-only traversal cost — fan_out=200 own-tweets (v2)\n"
           "Filter Pushdown lands at the SQL/Neo4j floor on walker code",
           "Server traversal median (ms)", False, "{:.2f}")
plt.tight_layout()
out2 = os.path.join(OUT_DIR, "panel_a_engine_only.png")
plt.savefig(out2, dpi=150)
print(f"wrote {out2}")

fig3, ax = plt.subplots(figsize=(10, 6))
plot_panel(ax, "median_ms",
           "End-to-end HTTP round trip — fan_out=200 own-tweets (v2)\n"
           "Jaseci runtime adds a ~90 ms dispatch + ~4.5 ms/tweet response tax",
           "Client median (ms)  [log scale]", True, "{:.1f}")
plt.tight_layout()
out3 = os.path.join(OUT_DIR, "panel_b_end_to_end.png")
plt.savefig(out3, dpi=150)
print(f"wrote {out3}")

print()
print(f"{'sel%':>5}  ", end="")
for label, _, _, _ in BASELINES:
    print(f"{label[:14]:>16}", end="")
print()
print(f"{'':>5}  " + f"{'srv | cli':>16}" * len(BASELINES))
for sel in [2.0, 5.0, 10.0, 20.0, 50.0]:
    print(f"{sel:>5.0f}  ", end="")
    for _, path, _, _ in BASELINES:
        if not os.path.exists(path):
            print(f"{'-':>16}", end="")
            continue
        rows = read(path)
        match = next((r for r in rows if abs(float(r["selectivity_pct"]) - sel) < 0.01), None)
        if not match:
            print(f"{'-':>16}", end="")
            continue
        srv = float(match.get("server_traversal_median_ms", "nan") or "nan")
        cli = float(match["median_ms"])
        srv_s = f"{srv:.2f}" if srv == srv else "n/a"
        print(f"{srv_s:>7}|{cli:>7.1f} ", end="")
    print()
