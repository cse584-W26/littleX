"""Plot baseline (ablation-00) vs N3 (ablation-N3-fast-deserialize) side by side.

Same workload, same instrumented phases — the only difference is whether
Serializer._deserialize_archetype uses the per-class fast-path cache.

Outputs to ablation-base's results dir alongside the existing baseline plots:
  baseline_vs_n3_stacked.png       grouped bars per workload
  baseline_vs_n3_phases_<wl>.png   horizontal per-phase comparison
"""
from __future__ import annotations
import csv
import statistics
from collections import defaultdict
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path("/home/savini98/repos/jaseci/worktrees")
OUT = BASE / "ablation-base" / "ablation-bench" / "results"
CSVS = {
    "baseline": BASE / "ablation-base/ablation-bench/results/ablation-00-baseline.csv",
    "N3-fast-deserialize": BASE / "ablation-N3-fast-deserialize/ablation-bench/results/ablation-N3-fast-deserialize.csv",
}
WORKLOADS = ["fanout_100_sel_5pct", "fanout_200_sel_5pct", "fanout_500_sel_5pct"]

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


def load() -> dict[str, dict[str, list[dict]]]:
    out: dict[str, dict[str, list[dict]]] = {}
    for branch, p in CSVS.items():
        rows: dict[str, list[dict]] = defaultdict(list)
        with p.open() as f:
            for r in csv.DictReader(f):
                rows[r["workload"]].append(r)
        out[branch] = rows
    return out


def med(xs: list[float]) -> float:
    return statistics.median(xs) if xs else 0.0


def med_total(rows: list[dict]) -> float:
    return med([float(r["ms_total"]) for r in rows])


def med_phase(rows: list[dict], phase: str) -> float:
    col = f"phase_{phase}_total_ms"
    xs: list[float] = []
    for r in rows:
        v = r.get(col, "")
        if v:
            try:
                xs.append(float(v))
            except ValueError:
                pass
    return med(xs)


def plot_grouped(data: dict) -> Path:
    import numpy as np
    fig, ax = plt.subplots(figsize=(11, 6))
    branches = list(CSVS.keys())
    x = np.arange(len(WORKLOADS))
    width = 0.38
    for branch_i, branch in enumerate(branches):
        offset = (branch_i - 0.5) * width
        bottoms = [0.0] * len(WORKLOADS)
        for phase, alias, color in PHASES:
            vals = [med_phase(data[branch][w], phase) for w in WORKLOADS]
            ax.bar(x + offset, vals, width, bottom=bottoms, color=color,
                   edgecolor="white", linewidth=0.5,
                   label=alias if branch_i == 0 else None)
            bottoms = [b + v for b, v in zip(bottoms, vals)]
        for i, w in enumerate(WORKLOADS):
            t = med_total(data[branch][w])
            ax.text(i + offset, t, f" {t:.0f} ms", ha="center", va="bottom",
                    fontsize=8, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(WORKLOADS, rotation=10)
    for i, w in enumerate(WORKLOADS):
        b_total = med_total(data["baseline"][w])
        n3_total = med_total(data["N3-fast-deserialize"][w])
        delta = (n3_total - b_total) / b_total * 100.0 if b_total else 0
        ax.text(i, max(b_total, n3_total) * 1.08,
                f"Δ {delta:+.1f}%", ha="center", fontsize=9, color="black")
    ax.set_ylabel("median ms per bench_feed call (across 30 trials)")
    ax.set_title("Baseline vs N3 (cached typed fast-path deserializer)\n"
                 "left bar in each pair = baseline, right = N3")
    ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1.0), fontsize=8, frameon=False)
    plt.tight_layout()
    out = OUT / "baseline_vs_n3_stacked.png"
    fig.savefig(out, dpi=140)
    plt.close(fig)
    return out


def plot_hbar_pair(data: dict, wl: str) -> Path:
    branches = list(CSVS.keys())
    aliases_full = [alias for _, alias, _ in PHASES]
    vals_per_branch = {
        b: [med_phase(data[b][wl], p) for p, _, _ in PHASES]
        for b in branches
    }
    # Order by baseline magnitude descending
    order = sorted(range(len(PHASES)), key=lambda i: -vals_per_branch["baseline"][i])
    aliases = [aliases_full[i] for i in order]
    base_vals = [vals_per_branch["baseline"][i] for i in order]
    n3_vals = [vals_per_branch["N3-fast-deserialize"][i] for i in order]

    import numpy as np
    y = np.arange(len(aliases))
    fig, ax = plt.subplots(figsize=(11, 6))
    bar_h = 0.4
    ax.barh(y - bar_h / 2, base_vals, bar_h, label="baseline", color="#d62728")
    ax.barh(y + bar_h / 2, n3_vals, bar_h, label="N3 fast-deser", color="#1f77b4")
    for yi, (bv, nv) in enumerate(zip(base_vals, n3_vals)):
        if bv > 0:
            ax.text(bv + max(base_vals) * 0.005, yi - bar_h / 2,
                    f"{bv:.2f}", va="center", fontsize=8)
        if nv > 0:
            delta_pct = (nv - bv) / bv * 100.0 if bv else 0
            ax.text(nv + max(base_vals) * 0.005, yi + bar_h / 2,
                    f"{nv:.2f}  ({delta_pct:+.0f}%)", va="center",
                    fontsize=8, color="#1f77b4")
    ax.set_yticks(y)
    ax.set_yticklabels(aliases)
    ax.invert_yaxis()
    ax.set_xlabel("median ms per bench_feed call (30 trials)")
    base_total = med_total(data["baseline"][wl])
    n3_total = med_total(data["N3-fast-deserialize"][wl])
    delta = (n3_total - base_total) / base_total * 100.0 if base_total else 0
    ax.set_title(f"Baseline vs N3 @ {wl}\n"
                 f"end-to-end: baseline = {base_total:.1f} ms,  "
                 f"N3 = {n3_total:.1f} ms  ({delta:+.1f}%)")
    ax.legend(loc="lower right")
    plt.tight_layout()
    out = OUT / f"baseline_vs_n3_phases_{wl}.png"
    fig.savefig(out, dpi=140)
    plt.close(fig)
    return out


def main() -> None:
    data = load()
    print(f"wrote {plot_grouped(data)}")
    for w in WORKLOADS:
        print(f"wrote {plot_hbar_pair(data, w)}")
    # Numeric summary
    print("\nmedian ms_total per workload:")
    print(f"  {'workload':<24s} {'baseline':>10s} {'N3':>10s} {'Δms':>10s} {'Δ%':>8s}")
    for w in WORKLOADS:
        b = med_total(data["baseline"][w])
        n = med_total(data["N3-fast-deserialize"][w])
        d = n - b
        p = d / b * 100.0 if b else 0
        print(f"  {w:<24s} {b:>10.2f} {n:>10.2f} {d:>+10.2f} {p:>+7.1f}%")


if __name__ == "__main__":
    main()
