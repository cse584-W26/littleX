"""Aggregate ablation CSVs into a comparison report.

Reads every results/*.csv across all worktrees, computes per-phase medians
per (branch, workload), and writes:

  - results/aggregate.csv      one row per (branch, workload), per-phase columns
  - results/REPORT.md          markdown narrative + comparison tables
  - results/breakdown_<wl>.png stacked-bar chart of per-phase ms per branch
                               (matplotlib; skipped if not installed)

The report intentionally calls out the "where did the time go" view: each
branch's total bench_feed wall-clock is split into the phases instrumented
in `phase_timer.jac`, so a reader can see e.g. that disabling field_pushdown
shifts ms from `fetch.mongo.execute_plan.decode` to `materialize.post_filter`.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

BASE = Path("/home/savini98/repos/jaseci/worktrees")
OUT_DIR = Path(__file__).parent / "results"

# Display order — baseline first, then knobs-off, then "new feature" runs.
BRANCH_ORDER = [
    "ablation-00-baseline",
    "ablation-01-no-slice",
    "ablation-02-no-field",
    "ablation-03-no-idin",
    "ablation-04-no-topo",
    "ablation-05-all-off",
    "ablation-N2-OFF",
    "ablation-N2-ON",
    "ablation-N3-fast-deserialize",
]
WORKLOAD_ORDER = [
    "fanout_100_sel_5pct",
    "fanout_200_sel_5pct",
    "fanout_500_sel_5pct",
]


def find_csvs() -> list[Path]:
    # Only the per-ablation result files, not the aggregator's own output.
    return sorted(BASE.glob("*/ablation-bench/results/ablation-*.csv"))


def load_csv(p: Path) -> list[dict]:
    with p.open() as f:
        return list(csv.DictReader(f))


def _f(x: str | None, default: float = float("nan")) -> float:
    if x is None or x == "":
        return default
    try:
        return float(x)
    except ValueError:
        return default


def median_or_nan(xs: list[float]) -> float:
    xs = [x for x in xs if x == x]  # drop NaN
    return statistics.median(xs) if xs else float("nan")


def p95_or_nan(xs: list[float]) -> float:
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return float("nan")
    return xs[min(len(xs) - 1, max(0, int(0.95 * len(xs)) - 1))]


def aggregate(rows: list[dict]) -> dict[tuple[str, str], dict[str, Any]]:
    by_key: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        by_key[(r["branch"], r["workload"])].append(r)

    out: dict[tuple[str, str], dict[str, Any]] = {}
    for key, group in by_key.items():
        ms_totals = [_f(r["ms_total"]) for r in group]
        agg: dict[str, Any] = {
            "n": len(group),
            "ms_total_median": median_or_nan(ms_totals),
            "ms_total_p95": p95_or_nan(ms_totals),
        }
        for label in ("ms_own_tweets", "ms_follow_tweets",
                      "ms_resolve_viewer", "ms_highlike"):
            if any(label in r for r in group):
                agg[f"{label}_median"] = median_or_nan([_f(r.get(label, "")) for r in group])

        # Collect all phase columns observed
        phase_cols: set[str] = set()
        for r in group:
            for k in r:
                if k.startswith("phase_") and k.endswith("_total_ms"):
                    phase_cols.add(k)
        for col in phase_cols:
            agg[col + "_median"] = median_or_nan([_f(r.get(col, "")) for r in group])
        out[key] = agg
    return out


def write_aggregate_csv(agg: dict, path: Path) -> None:
    all_keys: list[str] = []
    seen: set[str] = set()
    for v in agg.values():
        for k in v:
            if k not in seen:
                all_keys.append(k)
                seen.add(k)
    fieldnames = ["branch", "workload"] + all_keys
    rows = []
    for (branch, wl), v in agg.items():
        r = {"branch": branch, "workload": wl, **v}
        rows.append(r)
    rows.sort(key=lambda r: (BRANCH_ORDER.index(r["branch"]) if r["branch"] in BRANCH_ORDER else 99,
                             WORKLOAD_ORDER.index(r["workload"]) if r["workload"] in WORKLOAD_ORDER else 99))
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def fmt(x: float, places: int = 2) -> str:
    if x != x:
        return "—"
    return f"{x:.{places}f}"


def slug(name: str, prefix: str) -> str:
    return name[len(prefix):] if name.startswith(prefix) else name


# Phase grouping for the comparison table (alias short names that fit).
PHASE_GROUPS = [
    ("topology.lookup",                     "topo lookup"),
    ("topology.lookup_ordered",             "topo ordered"),
    ("materialize.batch_get",               "materialize"),
    ("materialize.post_filter",             "post-filter"),
    ("strategy.pushdown",                   "strategy.pushdown"),
    ("fetch.mongo.execute_plan.find",       "mongo find (push)"),
    ("fetch.mongo.execute_plan.decode",     "mongo decode (push)"),
    ("fetch.mongo.batch_get.find",          "mongo find (batch)"),
    ("fetch.mongo.batch_get.decode",        "mongo decode (batch)"),
]


def write_markdown(agg: dict, path: Path) -> None:
    branches = sorted({b for (b, _) in agg}, key=lambda b: BRANCH_ORDER.index(b) if b in BRANCH_ORDER else 99)
    workloads = sorted({w for (_, w) in agg}, key=lambda w: WORKLOAD_ORDER.index(w) if w in WORKLOAD_ORDER else 99)

    lines: list[str] = []
    lines.append("# Topology + Pushdown Ablation Report")
    lines.append("")
    lines.append(f"_LittleX-shaped feed workload (own tweets + followed tweets), 30 measured trials per workload after 5 warmup, "
                 f"phase data captured by `jaclang.runtimelib.phase_timer`._")
    lines.append("")
    lines.append("## End-to-end median per workload (ms)")
    lines.append("")
    header = "| branch | " + " | ".join(workloads) + " |"
    sep = "|---|" + "|".join("---:" for _ in workloads) + "|"
    lines.append(header)
    lines.append(sep)
    for b in branches:
        row = [b]
        for w in workloads:
            v = agg.get((b, w))
            row.append(fmt(v["ms_total_median"]) if v else "—")
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")

    # Per-workload phase tables: one big "where did the time go" panel per workload
    for w in workloads:
        lines.append(f"## Phase breakdown @ {w} (median ms across 30 trials)")
        lines.append("")
        cols = [b for b in branches if (b, w) in agg]
        if not cols:
            continue
        head = "| phase | " + " | ".join(slug(c, "ablation-") for c in cols) + " |"
        sep = "|---|" + "|".join("---:" for _ in cols) + "|"
        lines.append(head)
        lines.append(sep)
        for phase, alias in PHASE_GROUPS:
            col = f"phase_{phase}_total_ms_median"
            vals = [agg[(b, w)].get(col, float("nan")) for b in cols]
            if all(v != v for v in vals):
                continue
            lines.append("| " + alias + " | " + " | ".join(fmt(v, 3) for v in vals) + " |")
        # End-to-end row for orientation
        lines.append("| **ms_total (median)** | " +
                     " | ".join(fmt(agg[(b, w)]["ms_total_median"]) for b in cols) + " |")
        lines.append("")

    # Findings — generated from the data, not hand-wavy. Compares each ablation
    # against ablation-00-baseline at the largest workload that's present in both.
    base_key_wl = next((w for w in WORKLOAD_ORDER[::-1] if ("ablation-00-baseline", w) in agg), None)
    if base_key_wl:
        lines.append(f"## Findings (vs `ablation-00-baseline` at `{base_key_wl}`)")
        lines.append("")
        base = agg[("ablation-00-baseline", base_key_wl)]
        base_total = base["ms_total_median"]
        for b in branches:
            if b == "ablation-00-baseline":
                continue
            v = agg.get((b, base_key_wl))
            if not v:
                continue
            delta = v["ms_total_median"] - base_total
            pct = (delta / base_total * 100.0) if base_total else float("nan")
            sign = "+" if delta >= 0 else ""
            lines.append(f"- **{b}**: {fmt(v['ms_total_median'])} ms ({sign}{fmt(delta)} ms, {sign}{fmt(pct, 1)}%)")
        lines.append("")

    lines.append("## Phase legend")
    lines.append("")
    lines.append("| phase | what it measures |")
    lines.append("|---|---|")
    lines.append("| topo lookup | `TopologyIndex.resolve_chain` — pure dict lookup on SAM |")
    lines.append("| topo ordered | `TopologyIndex.resolve_chain_ordered` — single-hop walk in edge-insertion order |")
    lines.append("| materialize | floor: `mem.batch_get(ids)` — bulk anchor materialization |")
    lines.append("| post-filter | floor: Python predicate loop above the materialized result |")
    lines.append("| strategy.pushdown | full backend `execute_plan` — Mongo native filter+cursor iter |")
    lines.append("| mongo find (push) | `MongoBackend.execute_plan` — `collection.find(filter)` setup |")
    lines.append("| mongo decode (push) | `MongoBackend.execute_plan` — per-doc deserialize loop |")
    lines.append("| mongo find (batch) | `MongoBackend.batch_get` — `_id $in` find |")
    lines.append("| mongo decode (batch) | `MongoBackend.batch_get` — per-doc deserialize loop |")
    path.write_text("\n".join(lines))


def write_charts(agg: dict, out_dir: Path) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as e:
        print(f"[aggregate] matplotlib unavailable, skipping chart: {e}")
        return

    branches = sorted({b for (b, _) in agg}, key=lambda b: BRANCH_ORDER.index(b) if b in BRANCH_ORDER else 99)
    workloads = sorted({w for (_, w) in agg}, key=lambda w: WORKLOAD_ORDER.index(w) if w in WORKLOAD_ORDER else 99)

    for w in workloads:
        cols = [b for b in branches if (b, w) in agg]
        if not cols:
            continue
        phase_keys = [(p, alias) for p, alias in PHASE_GROUPS
                      if any(f"phase_{p}_total_ms_median" in agg[(b, w)] and
                             agg[(b, w)][f"phase_{p}_total_ms_median"] == agg[(b, w)][f"phase_{p}_total_ms_median"]
                             for b in cols)]
        if not phase_keys:
            continue

        fig, ax = plt.subplots(figsize=(max(8, 1.4 * len(cols)), 5))
        bottom = [0.0] * len(cols)
        for phase, alias in phase_keys:
            vals = []
            for b in cols:
                v = agg[(b, w)].get(f"phase_{phase}_total_ms_median", float("nan"))
                vals.append(0.0 if v != v else v)
            ax.bar([slug(c, "ablation-") for c in cols], vals, bottom=bottom, label=alias)
            bottom = [bi + vi for bi, vi in zip(bottom, vals)]
        # Total markers
        totals = [agg[(b, w)]["ms_total_median"] for b in cols]
        for i, t in enumerate(totals):
            ax.text(i, t, f"{t:.0f} ms", ha="center", va="bottom", fontsize=8)
        ax.set_ylabel("median ms per bench_feed call")
        ax.set_title(f"Phase breakdown @ {w}")
        ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1.0), fontsize=8)
        plt.xticks(rotation=20, ha="right")
        plt.tight_layout()
        out = out_dir / f"breakdown_{w}.png"
        fig.savefig(out, dpi=130)
        plt.close(fig)
        print(f"[aggregate] wrote {out}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    csvs = find_csvs()
    print(f"[aggregate] loading {len(csvs)} CSV(s):")
    for c in csvs:
        print(f"  {c}")

    rows: list[dict] = []
    for c in csvs:
        rows.extend(load_csv(c))
    print(f"[aggregate] {len(rows)} total trials")

    agg = aggregate(rows)
    print(f"[aggregate] {len(agg)} (branch, workload) combos")

    write_aggregate_csv(agg, out_dir / "aggregate.csv")
    print(f"[aggregate] wrote {out_dir / 'aggregate.csv'}")
    write_markdown(agg, out_dir / "REPORT.md")
    print(f"[aggregate] wrote {out_dir / 'REPORT.md'}")
    write_charts(agg, out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
