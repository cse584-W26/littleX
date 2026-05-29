"""Plot phase breakdowns for the current upstream-main baseline only.

Reads ablation-00-baseline.csv (the unchanged upstream/main + jac-scale +
Mongo run with topology index on and all Mongo capabilities declared).
Outputs:
  baseline_stacked.png   stacked bars across fanout 100 / 200 / 500
  baseline_pie_<wl>.png  per-workload "where the time went" pie
"""
from __future__ import annotations
import csv
import statistics
from collections import defaultdict
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

CSV = Path("/home/savini98/repos/jaseci/worktrees/ablation-base/ablation-bench/results/ablation-00-baseline.csv")
OUT = CSV.parent
WORKLOADS = ["fanout_100_sel_5pct", "fanout_200_sel_5pct", "fanout_500_sel_5pct"]

# Display order, alias, and color — bottom to top in the stack
PHASES = [
    ("topology.lookup",                  "topology.lookup",            "#1f77b4"),
    ("topology.lookup_ordered",          "topology.lookup_ordered",    "#aec7e8"),
    ("materialize.batch_get",            "materialize.batch_get",      "#2ca02c"),
    ("materialize.post_filter",          "materialize.post_filter",    "#98df8a"),
    ("fetch.mongo.execute_plan.find",    "mongo find (execute_plan)",  "#bcbd22"),
    ("fetch.mongo.execute_plan.decode",  "mongo decode (execute_plan)","#d62728"),
    ("fetch.mongo.batch_get.find",       "mongo find (batch_get)",     "#9467bd"),
    ("fetch.mongo.batch_get.decode",     "mongo decode (batch_get)",   "#ff7f0e"),
]


def load() -> dict[str, list[dict]]:
    rows: dict[str, list[dict]] = defaultdict(list)
    with CSV.open() as f:
        for r in csv.DictReader(f):
            rows[r["workload"]].append(r)
    return rows


def median_phase(rows: list[dict], phase: str) -> float:
    col = f"phase_{phase}_total_ms"
    xs: list[float] = []
    for r in rows:
        v = r.get(col, "")
        if v:
            try:
                xs.append(float(v))
            except ValueError:
                pass
    return statistics.median(xs) if xs else 0.0


def median_total(rows: list[dict]) -> float:
    return statistics.median(float(r["ms_total"]) for r in rows)


def plot_stacked(data: dict[str, list[dict]]) -> Path:
    fig, ax = plt.subplots(figsize=(9, 5.5))
    bottoms = [0.0] * len(WORKLOADS)
    for phase, alias, color in PHASES:
        vals = [median_phase(data[w], phase) for w in WORKLOADS]
        ax.bar(WORKLOADS, vals, bottom=bottoms, label=alias, color=color, edgecolor="white", linewidth=0.5)
        bottoms = [b + v for b, v in zip(bottoms, vals)]
    # Total markers
    for i, w in enumerate(WORKLOADS):
        t = median_total(data[w])
        ax.text(i, t, f"  {t:.0f} ms", ha="center", va="bottom", fontsize=10, fontweight="bold")
    ax.set_ylabel("median ms per bench_feed call (across 30 trials)")
    ax.set_title("Upstream main baseline — phase breakdown\n(jac-scale + MongoDB, topology index ON, all Mongo capabilities declared)")
    ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1.0), fontsize=8, frameon=False)
    plt.xticks(rotation=10)
    plt.tight_layout()
    out = OUT / "baseline_stacked.png"
    fig.savefig(out, dpi=140)
    plt.close(fig)
    return out


def plot_hbar(data: dict[str, list[dict]], wl: str) -> Path:
    """Horizontal bar chart sorted desc by ms — readable across the 4-orders-of-
    magnitude span between mongo decode (~500ms) and topology lookup (~0.5ms)."""
    rows = []
    total = 0.0
    for phase, alias, color in PHASES:
        v = median_phase(data[wl], phase)
        if v > 0:
            rows.append((alias, v, color))
            total += v
    rows.sort(key=lambda r: r[1], reverse=True)
    median_e2e = median_total(data[wl])

    fig, ax = plt.subplots(figsize=(10, 5))
    aliases = [r[0] for r in rows]
    vals = [r[1] for r in rows]
    colors = [r[2] for r in rows]
    bars = ax.barh(aliases, vals, color=colors, edgecolor="white", linewidth=0.5)
    for bar, v in zip(bars, vals):
        pct = v / total * 100.0
        # Place label outside the bar so it's readable for tiny bars too
        ax.text(v + total * 0.005, bar.get_y() + bar.get_height() / 2,
                f"{v:.2f} ms  ({pct:.1f}%)", va="center", fontsize=9)
    ax.set_xlabel("median ms per bench_feed call (across 30 trials)")
    ax.set_xlim(0, max(vals) * 1.25)
    ax.invert_yaxis()
    ax.set_title(
        f"Upstream main baseline @ {wl}\n"
        f"phase total = {total:.1f} ms; end-to-end = {median_e2e:.1f} ms; "
        f"gap {median_e2e - total:.1f} ms = HTTP/FastAPI + Python plumbing",
        fontsize=11,
    )
    plt.tight_layout()
    out = OUT / f"baseline_phases_{wl}.png"
    fig.savefig(out, dpi=140)
    plt.close(fig)
    return out


def main() -> None:
    data = load()
    out = plot_stacked(data)
    print(f"wrote {out}")
    for w in WORKLOADS:
        out = plot_hbar(data, w)
        print(f"wrote {out}")


if __name__ == "__main__":
    main()
