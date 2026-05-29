"""Generate cross-implementation comparison charts (v2 — CSV-driven, 5 backends).

This is the successor to generate_comparison_charts.py. The original hardcoded
every value inline, did not include Neo4j, and was based on pre-fix SQLAlchemy
numbers (e.g. SQL Lurker 0.5x = 435 ms when today's fair-ORM SQL = 35 ms — a
12x discrepancy). This version reads from CSVs so re-runs auto-refresh.

Five backends compared:

  Naive SAM       (red)   — pre-pushdown Jac runtime, from Naive_SAM/
  New SAM         (green) — post-pushdown Jac runtime, from New_SAM/
  Filter Pushdown (blue)  — alt Jac variant, from Filter_Pushdown/
  SQLAlchemy      (amber) — Flask + Postgres on K8s with fair-ORM fixes,
                            from littleX_sqlalchemy/benchmarks/Postgres_K8s_results/
  Neo4j           (purple)— Neo4j on K8s, from Neo4j/neo4j_*_results/

The Jac variants are read from saved CSVs that were taken in earlier sessions
(not on today's minikube). The SQLAlchemy and Neo4j curves are from today's
fair-ORM K8s session. This is documented as a methodological caveat in the
chart titles where the topology mismatch is most visible.

Output: comparison_charts_v2/ — 12 PNGs in the same numbering scheme as the
original comparison_charts/, so they are visually swappable.

Usage:
    python generate_comparison_charts_v2.py
"""

import csv
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(HERE, "comparison_charts_v2")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Source roots
JAC_NAIVE_ROOT  = os.path.join(HERE, "Naive_SAM")
JAC_NEW_ROOT    = os.path.join(HERE, "New_SAM")
JAC_FP_ROOT     = os.path.join(HERE, "Filter_Pushdown")
SQL_ROOT        = os.path.join(HERE, "..", "littleX_sqlalchemy", "benchmarks", "Postgres_K8s_results")
HT_ROOT         = os.path.join(HERE, "..", "littleX_postgres_handtuned", "benchmarks", "Postgres_handtuned_K8s_results")
NEO_ROOT        = os.path.join(HERE, "Neo4j")

# Visual identity — keep these in sync with generate_combined_charts.py.
LABEL_NAIVE = "Naive SAM"
LABEL_NEW = "New SAM"
LABEL_FP = "Filter Pushdown"
LABEL_SQL = "SQLAlchemy"
LABEL_HT = "PG hand-tuned"
LABEL_NEO = "Neo4j"

COLORS = {
    LABEL_NAIVE: "#ef4444",   # red
    LABEL_NEW:   "#22c55e",   # green
    LABEL_FP:    "#3b82f6",   # blue
    LABEL_SQL:   "#f59e0b",   # amber
    LABEL_HT:    "#0f766e",   # teal — sits visually between SQL (amber) and Neo4j (purple)
    LABEL_NEO:   "#9333ea",   # purple
}
MARKERS = {
    LABEL_NAIVE: "o",
    LABEL_NEW:   "s",
    LABEL_FP:    "^",
    LABEL_SQL:   "D",
    LABEL_HT:    "P",         # plus-sign — distinct from the other markers
    LABEL_NEO:   "v",
}
ORDER = [LABEL_NAIVE, LABEL_NEW, LABEL_FP, LABEL_SQL, LABEL_HT, LABEL_NEO]


# ---------------------------------------------------------------------------
# CSV helpers (same logic as generate_combined_charts.py post-fix)
# ---------------------------------------------------------------------------

def _read_csv(path):
    """Tolerant CSV reader: strips comment lines only BEFORE the header.

    NOTE: only strips '#' lines BEFORE the first non-comment line. Several
    CSVs (notably the search bench) contain hashtag values like '#common'
    as legitimate data — treating those as comments would silently drop
    most of every search backend's data.
    """
    if not path or not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        raw = f.readlines()
    cleaned = []
    in_header = True
    for ln in raw:
        if in_header and ln.lstrip().startswith("#"):
            continue
        if not ln.strip():
            continue
        cleaned.append(ln)
        in_header = False
    if not cleaned:
        return None
    return list(csv.DictReader(cleaned))


def _to_float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _first_present(row, *keys):
    for k in keys:
        if k in row and row[k] not in (None, "", "None"):
            v = _to_float(row[k])
            if v is not None:
                return v
    return None


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------

def jac_path(root, bench_dir, file="results.csv"):
    return os.path.join(root, bench_dir, file)


def sql_path(bench_dir, file="results.csv"):
    return os.path.join(SQL_ROOT, bench_dir, file)


def ht_path(bench_dir, file="results.csv"):
    """Hand-tuned Postgres CSVs share the same per-bench layout as SQLAlchemy."""
    return os.path.join(HT_ROOT, bench_dir, file)


# Neo4j has a couple of historical naming exceptions
NEO_DIR = {
    "filter_pushdown": "neo4j_filter_pushdown_results",
    "evaluation":      "neo4j_eval_results",
    "archetypes":      "neo4j_archetype_results",
    "cache":           "neo4j_cache_results",
    "concurrent":      "neo4j_concurrent_results",
    "graph_ops":       "neo4j_graph_ops_results",
    "search":          "neo4j_search_results",
    "write_read":      "neo4j_write_read_results",
}


def neo_path(canonical, file="results.csv"):
    return os.path.join(NEO_ROOT, NEO_DIR[canonical], file)


# ---------------------------------------------------------------------------
# Save helper
# ---------------------------------------------------------------------------

def save(fig, name):
    path = os.path.join(OUTPUT_DIR, name)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  -> {os.path.relpath(path, HERE)}")


# ---------------------------------------------------------------------------
# Data extractors — small per-shape helpers used by multiple charts
# ---------------------------------------------------------------------------

def jac_eval(variant_root, fan_filter=None, sel_filter=None, metric="on_median_ms"):
    """Extract (key, value) from a Jac eval CSV. Returns sorted lists."""
    rows = _read_csv(jac_path(variant_root, "eval_results_run1"))
    if not rows:
        return [], []
    pts = []
    for r in rows:
        fan = _to_float(r.get("fan_out"))
        sel = _to_float(r.get("selectivity_pct"))
        if fan_filter is not None and fan != fan_filter:
            continue
        if sel_filter is not None and not sel_filter(sel):
            continue
        v = _to_float(r.get(metric))
        # Caller decides which axis to use as the X key — return both
        if v is not None and fan is not None and sel is not None:
            pts.append((sel, fan, v))
    return pts


def neo_eval(fan_filter=None, sel_filter=None):
    rows = _read_csv(neo_path("evaluation", "neo4j_results.csv"))
    if not rows:
        return []
    pts = []
    for r in rows:
        fan = _to_float(r.get("fan_out"))
        sel = _to_float(r.get("selectivity_pct"))
        if fan_filter is not None and fan != fan_filter:
            continue
        if sel_filter is not None and not sel_filter(sel):
            continue
        v = _to_float(r.get("neo4j_median_ms"))
        if v is not None and fan is not None and sel is not None:
            pts.append((sel, fan, v))
    return pts


def _eval_fanout_for_path(path):
    rows = _read_csv(path)
    if not rows:
        return []
    pts = []
    for r in rows:
        fan = _to_float(r.get("fan_out"))
        v = _to_float(r.get("median_ms"))
        if fan is not None and v is not None:
            pts.append((fan, v))
    pts.sort()
    return pts


def sql_eval_fanout():
    """SQL eval has no selectivity column — varies fan_out at fixed
    tweets_per_followee=3. Returns [(fan_out, median_ms), ...]."""
    return _eval_fanout_for_path(sql_path("evaluation"))


def ht_eval_fanout():
    return _eval_fanout_for_path(ht_path("evaluation"))


# ---------------------------------------------------------------------------
# Chart 1 — selectivity sweep at fan_out=200
# ---------------------------------------------------------------------------

def chart_01_selectivity():
    print("[01] selectivity sweep")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

    # Latency panel: bars per Jac variant + Neo4j point overlay + SQL hline
    sels_target = [50, 20, 10, 5, 2]

    def jac_lat_at_sel(variant_root):
        pts = jac_eval(variant_root, fan_filter=200)
        by_sel = {round(s): v for s, _, v in pts}
        return [by_sel.get(s) for s in sels_target]

    naive_lat = jac_lat_at_sel(JAC_NAIVE_ROOT)
    new_lat = jac_lat_at_sel(JAC_NEW_ROOT)
    fp_lat = jac_lat_at_sel(JAC_FP_ROOT)

    neo_pts = neo_eval(fan_filter=200)
    neo_by_sel = {round(s): v for s, _, v in neo_pts}
    neo_lat = [neo_by_sel.get(s) for s in sels_target]

    # SQL eval has no fan_out=200 row that aligns to selectivity — use the
    # fan_out=200 latency from its sweep as a horizontal reference line.
    sql_fan = sql_eval_fanout()
    sql_at_200 = next((v for f, v in sql_fan if f == 200), None)
    ht_fan = ht_eval_fanout()
    ht_at_200 = next((v for f, v in ht_fan if f == 200), None)

    x = np.arange(len(sels_target))
    w = 0.18

    def plot_bar(offset_idx, n_bars, vals, label):
        offset = (offset_idx - n_bars / 2 + 0.5) * w
        cleaned = [(i, v) for i, v in enumerate(vals) if v is not None and v > 0]
        if not cleaned:
            return
        xs = [i + offset for i, _ in cleaned]
        ys = [v for _, v in cleaned]
        ax1.bar(xs, ys, w, label=label, color=COLORS[label])

    n_bars = 4  # Naive, New, FP, Neo4j (SQL/HT are horizontal lines)
    plot_bar(0, n_bars, naive_lat, LABEL_NAIVE)
    plot_bar(1, n_bars, new_lat, LABEL_NEW)
    plot_bar(2, n_bars, fp_lat, LABEL_FP)
    plot_bar(3, n_bars, neo_lat, LABEL_NEO)

    if sql_at_200 is not None:
        ax1.axhline(y=sql_at_200, color=COLORS[LABEL_SQL], linestyle="--",
                    linewidth=2, label=f"{LABEL_SQL} ({sql_at_200:.0f}ms @ fan=200)")
    if ht_at_200 is not None:
        ax1.axhline(y=ht_at_200, color=COLORS[LABEL_HT], linestyle=":",
                    linewidth=2, label=f"{LABEL_HT} ({ht_at_200:.0f}ms @ fan=200)")

    ax1.set_xticks(x)
    ax1.set_xticklabels([f"{s}%" for s in sels_target])
    ax1.set_xlabel("Selectivity (% target edges)")
    ax1.set_ylabel("Median Latency (ms) — INDEX ON / cold start")
    ax1.set_title("Feed Load Latency vs Selectivity\n(fan-out = 200)")
    ax1.set_yscale("log")
    ax1.legend(fontsize=7)
    ax1.grid(True, alpha=0.3, axis="y", which="both")

    # Speedup panel: Jac variants only (Neo4j and SQL have no OFF mode)
    def jac_speedup(variant_root):
        rows = _read_csv(jac_path(variant_root, "eval_results_run1"))
        if not rows:
            return [None] * len(sels_target)
        by_sel = {}
        for r in rows:
            if _to_float(r.get("fan_out")) != 200:
                continue
            sel = _to_float(r.get("selectivity_pct"))
            sp = _to_float(r.get("speedup"))
            if sel is not None and sp is not None:
                by_sel[round(sel)] = sp
        return [by_sel.get(s) for s in sels_target]

    naive_sp = jac_speedup(JAC_NAIVE_ROOT)
    new_sp = jac_speedup(JAC_NEW_ROOT)
    fp_sp = jac_speedup(JAC_FP_ROOT)

    for vals, label in [(naive_sp, LABEL_NAIVE), (new_sp, LABEL_NEW), (fp_sp, LABEL_FP)]:
        cleaned = [(s, v) for s, v in zip(sels_target, vals) if v is not None]
        if cleaned:
            ax2.plot([c[0] for c in cleaned], [c[1] for c in cleaned],
                     marker=MARKERS[label], color=COLORS[label],
                     linewidth=2, markersize=8, label=label)

    ax2.set_xlabel("Selectivity (%)")
    ax2.set_ylabel("Speedup (INDEX ON vs OFF)")
    ax2.set_title("Index Speedup vs Selectivity\n(Jac OFF/ON sweep, fan-out = 200)")
    ax2.invert_xaxis()
    ax2.legend(fontsize=8)
    ax2.grid(True, alpha=0.3)

    plt.suptitle("Benchmark 1: Core Topology Index — Selectivity Sweep",
                 fontsize=14, fontweight="bold")
    plt.tight_layout()
    save(fig, "01_selectivity_sweep.png")


# ---------------------------------------------------------------------------
# Chart 2 — fan-out sweep at ~5% selectivity
# ---------------------------------------------------------------------------

def chart_02_fanout():
    print("[02] fan-out sweep")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

    sel_5 = lambda s: s is not None and 4 <= s <= 6
    fan_target = [50, 100, 200, 400, 500]

    def jac_at_fan(variant_root):
        pts = jac_eval(variant_root, sel_filter=sel_5)
        by_fan = {int(f): v for _, f, v in pts}
        return [by_fan.get(f) for f in fan_target]

    def neo_at_fan():
        pts = neo_eval(sel_filter=sel_5)
        by_fan = {int(f): v for _, f, v in pts}
        return [by_fan.get(f) for f in fan_target]

    naive = jac_at_fan(JAC_NAIVE_ROOT)
    new = jac_at_fan(JAC_NEW_ROOT)
    fp = jac_at_fan(JAC_FP_ROOT)
    neo = neo_at_fan()

    sql_fan = sql_eval_fanout()
    sql_by_fan = dict(sql_fan)
    sql = [sql_by_fan.get(f) for f in fan_target]

    ht_fan = ht_eval_fanout()
    ht_by_fan = dict(ht_fan)
    ht = [ht_by_fan.get(f) for f in fan_target]

    for vals, label in [
        (naive, LABEL_NAIVE), (new, LABEL_NEW), (fp, LABEL_FP),
        (sql, LABEL_SQL), (ht, LABEL_HT), (neo, LABEL_NEO),
    ]:
        cleaned = [(f, v) for f, v in zip(fan_target, vals) if v is not None]
        if cleaned:
            ax1.plot([c[0] for c in cleaned], [c[1] for c in cleaned],
                     marker=MARKERS[label], color=COLORS[label],
                     linewidth=2, markersize=8, label=label)
    ax1.set_xlabel("Fan-out (total outgoing edges)")
    ax1.set_ylabel("Median Latency (ms)")
    ax1.set_title("Feed Load Latency vs Fan-out\n(~5% selectivity for Jac/Neo · SQL fixed at tweets/followee=3)")
    ax1.set_yscale("log")
    ax1.legend(fontsize=8)
    ax1.grid(True, alpha=0.3, which="both")

    # Speedup panel
    def jac_sp_at_fan(variant_root):
        rows = _read_csv(jac_path(variant_root, "eval_results_run1"))
        if not rows:
            return [None] * len(fan_target)
        by_fan = {}
        for r in rows:
            sel = _to_float(r.get("selectivity_pct"))
            if not (sel is not None and 4 <= sel <= 6):
                continue
            f = _to_float(r.get("fan_out"))
            sp = _to_float(r.get("speedup"))
            if f is not None and sp is not None:
                by_fan[int(f)] = sp
        return [by_fan.get(f) for f in fan_target]

    for variant_root, label in [
        (JAC_NAIVE_ROOT, LABEL_NAIVE),
        (JAC_NEW_ROOT, LABEL_NEW),
        (JAC_FP_ROOT, LABEL_FP),
    ]:
        vals = jac_sp_at_fan(variant_root)
        cleaned = [(f, v) for f, v in zip(fan_target, vals) if v is not None]
        if cleaned:
            ax2.plot([c[0] for c in cleaned], [c[1] for c in cleaned],
                     marker=MARKERS[label], color=COLORS[label],
                     linewidth=2, markersize=8, label=label)

    ax2.set_xlabel("Fan-out (total edges)")
    ax2.set_ylabel("Speedup (INDEX ON vs OFF)")
    ax2.set_title("Jac Index Speedup vs Fan-out\n(~5% selectivity)")
    ax2.legend(fontsize=8)
    ax2.grid(True, alpha=0.3)

    plt.suptitle("Benchmark 1b: Core Topology Index — Fan-out Sweep",
                 fontsize=14, fontweight="bold")
    plt.tight_layout()
    save(fig, "02_fanout_sweep.png")


# ---------------------------------------------------------------------------
# Chart 3 — archetype sweep
# ---------------------------------------------------------------------------

def chart_03_archetype():
    print("[03] archetype sweep")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

    archetypes = ["Lurker", "Celebrity", "Power User", "Bot/Spammer", "Channel Admin"]

    def jac_arch(variant_root, metric="on_median_ms", scale=0.5):
        rows = _read_csv(jac_path(variant_root, "archetype_results"))
        if not rows:
            return {a: None for a in archetypes}
        out = {}
        for r in rows:
            if _to_float(r.get("scale")) != scale:
                continue
            v = _first_present(r, metric)
            out[r.get("archetype")] = v
        return out

    def sql_or_neo_arch(rows, scale=0.5):
        if not rows:
            return {a: None for a in archetypes}
        out = {}
        for r in rows:
            if _to_float(r.get("scale")) != scale:
                continue
            v = _first_present(r, "median_ms")
            out[r.get("archetype")] = v
        return out

    # The Jac CSV has a known anomaly: Lurker 0.5x ON-median is ~0.5ms
    # because it lands in cache. The original chart uses Lurker 0.1x for
    # this column instead. We replicate that fix.
    def fix_lurker(variant_root, d):
        rows = _read_csv(jac_path(variant_root, "archetype_results"))
        if not rows:
            return d
        for r in rows:
            if r.get("archetype") == "Lurker" and _to_float(r.get("scale")) == 0.1:
                v = _first_present(r, "on_median_ms")
                if v is not None:
                    d["Lurker"] = v
                break
        return d

    naive = fix_lurker(JAC_NAIVE_ROOT, jac_arch(JAC_NAIVE_ROOT))
    new = fix_lurker(JAC_NEW_ROOT, jac_arch(JAC_NEW_ROOT))
    fp = fix_lurker(JAC_FP_ROOT, jac_arch(JAC_FP_ROOT))
    sql = sql_or_neo_arch(_read_csv(sql_path("archetypes")))
    ht = sql_or_neo_arch(_read_csv(ht_path("archetypes")))
    neo = sql_or_neo_arch(_read_csv(neo_path("archetypes")))

    labels = ["Lurker\n(0.1x)", "Celebrity\n(0.5x)", "Power User\n(0.5x)",
              "Bot/Spammer\n(0.5x)", "Channel Admin\n(0.5x)"]

    x = np.arange(len(archetypes))
    n_bars = 6
    w = 0.14

    def plot_bars(offset_idx, data, label):
        offset = (offset_idx - n_bars / 2 + 0.5) * w
        cleaned = [(i, data.get(a)) for i, a in enumerate(archetypes)
                   if data.get(a) is not None]
        if not cleaned:
            return
        xs = [i + offset for i, _ in cleaned]
        ys = [v for _, v in cleaned]
        ax1.bar(xs, ys, w, label=label, color=COLORS[label])

    plot_bars(0, naive, LABEL_NAIVE)
    plot_bars(1, new, LABEL_NEW)
    plot_bars(2, fp, LABEL_FP)
    plot_bars(3, sql, LABEL_SQL)
    plot_bars(4, ht, LABEL_HT)
    plot_bars(5, neo, LABEL_NEO)

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8)
    ax1.set_ylabel("Median Latency (ms) — INDEX ON / cold start")
    ax1.set_title("Feed Load Latency by User Archetype")
    ax1.set_yscale("log")
    ax1.legend(fontsize=7)
    ax1.grid(True, alpha=0.3, axis="y", which="both")

    # Speedup panel — Jac variants only (Neo4j and SQL have no OFF mode)
    def jac_sp(variant_root, scale=0.5):
        rows = _read_csv(jac_path(variant_root, "archetype_results"))
        if not rows:
            return {a: None for a in archetypes}
        out = {}
        for r in rows:
            target_scale = 0.1 if r.get("archetype") == "Lurker" else scale
            if _to_float(r.get("scale")) != target_scale:
                continue
            sp = _first_present(r, "speedup")
            out[r.get("archetype")] = sp
        return out

    naive_sp = jac_sp(JAC_NAIVE_ROOT)
    new_sp = jac_sp(JAC_NEW_ROOT)
    fp_sp = jac_sp(JAC_FP_ROOT)

    n_bars2 = 3
    w2 = 0.25
    for offset_idx, (data, label) in enumerate([
        (naive_sp, LABEL_NAIVE), (new_sp, LABEL_NEW), (fp_sp, LABEL_FP)
    ]):
        offset = (offset_idx - n_bars2 / 2 + 0.5) * w2
        cleaned = [(i, data.get(a)) for i, a in enumerate(archetypes)
                   if data.get(a) is not None]
        if not cleaned:
            continue
        xs = [i + offset for i, _ in cleaned]
        ys = [v for _, v in cleaned]
        ax2.bar(xs, ys, w2, label=label, color=COLORS[label])

    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=8)
    ax2.set_ylabel("Speedup (INDEX ON vs OFF)")
    ax2.set_title("Jac Index Speedup by User Archetype")
    ax2.legend(fontsize=8)
    ax2.grid(True, alpha=0.3, axis="y")

    plt.suptitle("Benchmark 2: User Archetype Sweep", fontsize=14, fontweight="bold")
    plt.tight_layout()
    save(fig, "03_archetype_sweep.png")


# ---------------------------------------------------------------------------
# Charts 4 & 5 — concurrent (read-only / mixed)
# ---------------------------------------------------------------------------

def _concurrent_chart(mode_name, file_label, fname):
    print(f"[{file_label}] concurrent {mode_name}")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

    def get_series(rows, metric):
        if not rows:
            return [], []
        pts = []
        for r in rows:
            if r.get("mode") != mode_name:
                continue
            c = _to_float(r.get("concurrency"))
            v = _to_float(r.get(metric))
            if c is not None and v is not None:
                pts.append((c, v))
        pts.sort()
        return [p[0] for p in pts], [p[1] for p in pts]

    sources = {
        LABEL_NAIVE: _read_csv(jac_path(JAC_NAIVE_ROOT, "concurrent_results")),
        LABEL_NEW:   _read_csv(jac_path(JAC_NEW_ROOT, "concurrent_results")),
        LABEL_FP:    _read_csv(jac_path(JAC_FP_ROOT, "concurrent_results")),
        LABEL_SQL:   _read_csv(sql_path("concurrent")),
        LABEL_HT:    _read_csv(ht_path("concurrent")),
        LABEL_NEO:   _read_csv(neo_path("concurrent")),
    }

    for label in ORDER:
        rows = sources[label]
        x, y = get_series(rows, "throughput_rps")
        if x:
            ax1.plot(x, y, marker=MARKERS[label], color=COLORS[label],
                     linewidth=2, markersize=8, label=label)
    ax1.set_xlabel("Concurrent Users")
    ax1.set_ylabel("Throughput (req/s)")
    ax1.set_title(f"{mode_name.replace('-', ' ').title()} Throughput vs Concurrency")
    ax1.legend(fontsize=8)
    ax1.grid(True, alpha=0.3)

    for label in ORDER:
        rows = sources[label]
        x, y = get_series(rows, "p50_ms")
        if x:
            ax2.plot(x, y, marker=MARKERS[label], color=COLORS[label],
                     linewidth=2, markersize=8, label=label)
    ax2.set_xlabel("Concurrent Users")
    ax2.set_ylabel("p50 Latency (ms)")
    ax2.set_title(f"{mode_name.replace('-', ' ').title()} p50 Latency vs Concurrency")
    ax2.set_yscale("log")
    ax2.legend(fontsize=8)
    ax2.grid(True, alpha=0.3, which="both")

    plt.suptitle(f"Benchmark 3: Concurrent Load Test ({mode_name})",
                 fontsize=14, fontweight="bold")
    plt.tight_layout()
    save(fig, fname)


def chart_04_concurrent_readonly():
    _concurrent_chart("read-only", "04", "04_concurrent_readonly.png")


def chart_05_concurrent_mixed():
    _concurrent_chart("mixed-80/20", "05", "05_concurrent_mixed.png")


# ---------------------------------------------------------------------------
# Chart 6 — write/read latency + visibility
# ---------------------------------------------------------------------------

def chart_06_write_read():
    print("[06] write/read")
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(20, 6))

    # Jac variants have S1-S5 (warm/cold pairs); SQL/Neo have S1/S2/S3.
    # Match by short name (S1, S2, S3 from SQL/Neo) and pick the WARM Jac
    # variant where multiple rows share a prefix.
    def short(s):
        return s.split(":")[0].strip()

    def extract(rows, prefer_warm=False):
        if not rows:
            return {}
        out = {}
        for r in rows:
            sc = short(r.get("scenario", ""))
            if not sc:
                continue
            wm = _first_present(r, "write_median_ms")
            rm = _first_present(r, "read_median_ms")
            vis = _first_present(r, "visibility_pct")
            if wm is None or rm is None:
                continue
            label = r.get("scenario", "")
            if prefer_warm and "(cold)" in label and sc in out:
                continue  # keep warm
            if sc not in out or (prefer_warm and "(warm)" in label):
                out[sc] = (wm, rm, vis)
        return out

    naive = extract(_read_csv(jac_path(JAC_NAIVE_ROOT, "write_read_results")), prefer_warm=True)
    new = extract(_read_csv(jac_path(JAC_NEW_ROOT, "write_read_results")), prefer_warm=True)
    fp = extract(_read_csv(jac_path(JAC_FP_ROOT, "write_read_results")), prefer_warm=True)
    sql = extract(_read_csv(sql_path("write_read")))
    ht = extract(_read_csv(ht_path("write_read")))
    neo = extract(_read_csv(neo_path("write_read")))

    keys = ["S1", "S2", "S3"]
    titles = ["S1: Self", "S2: Cross-user", "S3: Follow-then-read"]

    n_bars = 6
    w = 0.14
    x = np.arange(len(keys))

    def plot_grouped(ax, idx_metric, ylabel, title):
        for offset_idx, label in enumerate(ORDER):
            data = {LABEL_NAIVE: naive, LABEL_NEW: new, LABEL_FP: fp,
                    LABEL_SQL: sql, LABEL_HT: ht, LABEL_NEO: neo}[label]
            offset = (offset_idx - n_bars / 2 + 0.5) * w
            vals = [data.get(k, (None, None, None))[idx_metric] for k in keys]
            cleaned = [(i, v) for i, v in enumerate(vals) if v is not None]
            if not cleaned:
                continue
            xs = [i + offset for i, _ in cleaned]
            ys = [v for _, v in cleaned]
            ax.bar(xs, ys, w, label=label, color=COLORS[label])
        ax.set_xticks(x)
        ax.set_xticklabels(titles, fontsize=8, rotation=10, ha="right")
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.set_yscale("log")
        ax.grid(True, alpha=0.3, axis="y", which="both")
        ax.legend(fontsize=7)

    plot_grouped(ax1, 0, "Write Latency (ms)", "Write Latency")
    plot_grouped(ax2, 1, "Read Latency (ms)", "Read Latency")

    # Visibility panel: S3 (follow-then-read) — historically the punchline
    s3_data = []
    s3_labels = []
    for label, data in [(LABEL_NAIVE, naive), (LABEL_NEW, new), (LABEL_FP, fp),
                        (LABEL_SQL, sql), (LABEL_HT, ht), (LABEL_NEO, neo)]:
        v = data.get("S3", (None, None, None))[2]
        if v is not None:
            s3_labels.append(label)
            s3_data.append(v)
    bars = ax3.bar(s3_labels, s3_data, color=[COLORS[l] for l in s3_labels])
    ax3.set_ylabel("Visibility (%)")
    ax3.set_title("S3: Follow-Then-Read Visibility")
    ax3.set_ylim(0, 120)
    ax3.grid(True, alpha=0.3, axis="y")
    for bar, val in zip(bars, s3_data):
        ax3.text(bar.get_x() + bar.get_width() / 2, val + 3, f"{val:.0f}%",
                 ha="center", fontsize=10, fontweight="bold")

    plt.suptitle("Benchmark 4: Write-Then-Read Latency & Visibility",
                 fontsize=14, fontweight="bold")
    plt.tight_layout()
    save(fig, "06_write_read.png")


# ---------------------------------------------------------------------------
# Chart 7 — graph operations (6-panel grid)
# ---------------------------------------------------------------------------

def chart_07_graph_ops():
    print("[07] graph ops")
    fig, axes = plt.subplots(2, 3, figsize=(20, 12))

    # ----- Sub-panel A: get_profile vs follower count -----
    def get_op_series(rows, op_name, value_keys=("warm_median_ms", "median_ms", "cold_median_ms")):
        if not rows:
            return {}
        out = {}
        for r in rows:
            if op_name not in (r.get("operation") or ""):
                continue
            n = _to_float(r.get("n"))
            v = _first_present(r, *value_keys)
            if n is not None and v is not None:
                out[int(n)] = v
        return out

    naive_gp = get_op_series(_read_csv(jac_path(JAC_NAIVE_ROOT, "graph_ops_results")), "get_profile",
                             value_keys=("cold_median_ms", "median_ms"))
    new_gp = get_op_series(_read_csv(jac_path(JAC_NEW_ROOT, "graph_ops_results")), "get_profile",
                           value_keys=("cold_median_ms", "median_ms"))
    fp_gp = get_op_series(_read_csv(jac_path(JAC_FP_ROOT, "graph_ops_results")), "get_profile",
                          value_keys=("cold_median_ms", "median_ms"))
    sql_gp = get_op_series(_read_csv(sql_path("graph_ops")), "get_profile")
    ht_gp = get_op_series(_read_csv(ht_path("graph_ops")), "get_profile")
    neo_gp = get_op_series(_read_csv(neo_path("graph_ops")), "get_profile")

    followers = sorted(set().union(*(d.keys() for d in (naive_gp, new_gp, fp_gp, sql_gp, ht_gp, neo_gp) if d)))
    if not followers:
        followers = [50, 200, 500]

    ax = axes[0, 0]
    for data, label in [(naive_gp, LABEL_NAIVE), (new_gp, LABEL_NEW), (fp_gp, LABEL_FP),
                        (sql_gp, LABEL_SQL), (ht_gp, LABEL_HT), (neo_gp, LABEL_NEO)]:
        xs = [f for f in followers if f in data]
        ys = [data[f] for f in xs]
        if xs:
            ax.plot(xs, ys, marker=MARKERS[label], color=COLORS[label],
                    linewidth=2, markersize=8, label=label)
    ax.set_xlabel("Followers")
    ax.set_ylabel("Latency (ms)")
    ax.set_title("get_profile")
    ax.set_yscale("log")
    ax.legend(fontsize=7)
    ax.grid(True, alpha=0.3, which="both")

    # ----- Sub-panel B: get_trending (Jac-only) -----
    naive_gt = get_op_series(_read_csv(jac_path(JAC_NAIVE_ROOT, "graph_ops_results")), "get_trending",
                             value_keys=("cold_median_ms",))
    new_gt = get_op_series(_read_csv(jac_path(JAC_NEW_ROOT, "graph_ops_results")), "get_trending",
                           value_keys=("cold_median_ms",))
    fp_gt = get_op_series(_read_csv(jac_path(JAC_FP_ROOT, "graph_ops_results")), "get_trending",
                          value_keys=("cold_median_ms",))

    tweets = sorted(set().union(*(d.keys() for d in (naive_gt, new_gt, fp_gt) if d)))
    ax = axes[0, 1]
    for data, label in [(naive_gt, LABEL_NAIVE), (new_gt, LABEL_NEW), (fp_gt, LABEL_FP)]:
        xs = [t for t in tweets if t in data]
        ys = [data[t] for t in xs]
        if xs:
            ax.plot(xs, ys, marker=MARKERS[label], color=COLORS[label],
                    linewidth=2, markersize=8, label=label)
    ax.set_xlabel("Total Tweets")
    ax.set_ylabel("Cold Latency (ms)")
    ax.set_title("get_trending  (Jac only)")
    ax.legend(fontsize=7)
    ax.grid(True, alpha=0.3)

    # ----- Sub-panel C: get_channels (Jac-only) -----
    naive_gc = get_op_series(_read_csv(jac_path(JAC_NAIVE_ROOT, "graph_ops_results")), "get_channels",
                             value_keys=("cold_median_ms",))
    new_gc = get_op_series(_read_csv(jac_path(JAC_NEW_ROOT, "graph_ops_results")), "get_channels",
                           value_keys=("cold_median_ms",))
    fp_gc = get_op_series(_read_csv(jac_path(JAC_FP_ROOT, "graph_ops_results")), "get_channels",
                          value_keys=("cold_median_ms",))

    channels = sorted(set().union(*(d.keys() for d in (naive_gc, new_gc, fp_gc) if d)))
    ax = axes[0, 2]
    if channels:
        x = np.arange(len(channels))
        w = 0.25
        for offset, (data, label) in enumerate([
            (naive_gc, LABEL_NAIVE), (new_gc, LABEL_NEW), (fp_gc, LABEL_FP)
        ]):
            ys = [data.get(c, 0) for c in channels]
            ax.bar(x + (offset - 1) * w, ys, w, label=label, color=COLORS[label])
        ax.set_xticks(x)
        ax.set_xticklabels([f"{c} ch" for c in channels])
    ax.set_ylabel("Cold Latency (ms)")
    ax.set_title("get_channels  (Jac only)")
    ax.legend(fontsize=7)
    ax.grid(True, alpha=0.3, axis="y")

    # ----- Sub-panel D: get_channel_detail (Jac-only) -----
    naive_gcd = get_op_series(_read_csv(jac_path(JAC_NAIVE_ROOT, "graph_ops_results")), "get_channel_detail",
                              value_keys=("cold_median_ms",))
    new_gcd = get_op_series(_read_csv(jac_path(JAC_NEW_ROOT, "graph_ops_results")), "get_channel_detail",
                            value_keys=("cold_median_ms",))
    fp_gcd = get_op_series(_read_csv(jac_path(JAC_FP_ROOT, "graph_ops_results")), "get_channel_detail",
                           value_keys=("cold_median_ms",))

    chan_d = sorted(set().union(*(d.keys() for d in (naive_gcd, new_gcd, fp_gcd) if d)))
    ax = axes[1, 0]
    if chan_d:
        x = np.arange(len(chan_d))
        w = 0.25
        for offset, (data, label) in enumerate([
            (naive_gcd, LABEL_NAIVE), (new_gcd, LABEL_NEW), (fp_gcd, LABEL_FP)
        ]):
            ys = [data.get(c, 0) for c in chan_d]
            ax.bar(x + (offset - 1) * w, ys, w, label=label, color=COLORS[label])
        ax.set_xticks(x)
        ax.set_xticklabels([f"{c} ch" for c in chan_d])
    ax.set_ylabel("Cold Latency (ms)")
    ax.set_title("get_channel_detail  (Jac only)")
    ax.legend(fontsize=7)
    ax.grid(True, alpha=0.3, axis="y")

    # ----- Sub-panel E: delete_tweet (cross-backend) -----
    def del_value(rows, key="delete_tweet (regular)"):
        if not rows:
            return None
        for r in rows:
            op = r.get("operation") or ""
            param = r.get("parameter") or ""
            if key == op or (key.startswith("delete_tweet") and op == "delete_tweet"):
                return _first_present(r, "cold_median_ms", "median_ms", "warm_median_ms")
        return None

    bars_data = {}
    for label, root in [(LABEL_NAIVE, JAC_NAIVE_ROOT), (LABEL_NEW, JAC_NEW_ROOT),
                        (LABEL_FP, JAC_FP_ROOT)]:
        v = del_value(_read_csv(jac_path(root, "graph_ops_results")), "delete_tweet (regular)")
        if v is not None:
            bars_data[label] = v
    sql_del = del_value(_read_csv(sql_path("graph_ops")), "delete_tweet")
    if sql_del is not None:
        bars_data[LABEL_SQL] = sql_del
    ht_del = del_value(_read_csv(ht_path("graph_ops")), "delete_tweet")
    if ht_del is not None:
        bars_data[LABEL_HT] = ht_del
    neo_del = del_value(_read_csv(neo_path("graph_ops")), "delete_tweet")
    if neo_del is not None:
        bars_data[LABEL_NEO] = neo_del

    ax = axes[1, 1]
    if bars_data:
        labels_order = [l for l in ORDER if l in bars_data]
        ys = [bars_data[l] for l in labels_order]
        bars = ax.bar(labels_order, ys, color=[COLORS[l] for l in labels_order])
        for bar, v in zip(bars, ys):
            ax.text(bar.get_x() + bar.get_width() / 2, v * 1.05, f"{v:.1f}",
                    ha="center", fontsize=9, fontweight="bold")
    ax.set_ylabel("Latency (ms)")
    ax.set_title("delete_tweet  (50 owned tweets)")
    ax.set_yscale("log")
    ax.grid(True, alpha=0.3, axis="y", which="both")

    # ----- Sub-panel F: improvement summary (Jac internal) -----
    ax = axes[1, 2]
    naive_root_data = _read_csv(jac_path(JAC_NAIVE_ROOT, "graph_ops_results"))
    new_root_data = _read_csv(jac_path(JAC_NEW_ROOT, "graph_ops_results"))
    fp_root_data = _read_csv(jac_path(JAC_FP_ROOT, "graph_ops_results"))

    def lookup(rows, op, param=None):
        if not rows:
            return None
        for r in rows:
            if r.get("operation") == op and (param is None or r.get("parameter") == param):
                return _first_present(r, "cold_median_ms")
        return None

    ops = [
        ("get_profile\n(500)",    "get_profile",            "500 followers"),
        ("get_trending\n(1000)",  "get_trending",           "1000 tweets"),
        ("get_channels\n(50)",    "get_channels",           "50 channels"),
        ("get_ch_detail\n(50)",   "get_channel_detail",     "50 channels (5 posts)"),
        ("delete\n(regular)",     "delete_tweet (regular)", None),
        ("delete\n(channel)",     "delete_tweet (channel)", None),
    ]
    op_labels = []
    new_impr = []
    fp_impr = []
    for label, op, param in ops:
        n = lookup(naive_root_data, op, param)
        nw = lookup(new_root_data, op, param)
        f = lookup(fp_root_data, op, param)
        if n and nw and f and n > 0:
            op_labels.append(label)
            new_impr.append((1 - nw / n) * 100)
            fp_impr.append((1 - f / n) * 100)

    if op_labels:
        y = np.arange(len(op_labels))
        h = 0.35
        ax.barh(y - h / 2, new_impr, h, label=LABEL_NEW, color=COLORS[LABEL_NEW], alpha=0.85)
        ax.barh(y + h / 2, fp_impr, h, label=LABEL_FP, color=COLORS[LABEL_FP], alpha=0.85)
        ax.set_yticks(y)
        ax.set_yticklabels(op_labels, fontsize=8)
        ax.set_xlabel("Improvement vs Naive SAM (%)")
        ax.set_title("New SAM & FP vs Naive SAM\n(cold start)")
        ax.legend(fontsize=8)
        ax.grid(True, alpha=0.3, axis="x")
        for i, (nv, fv) in enumerate(zip(new_impr, fp_impr)):
            ax.text(max(nv, fv) + 1, i, f"{nv:.0f}% / {fv:.0f}%",
                    va="center", fontsize=7, fontweight="bold")

    plt.suptitle("Benchmark 5: Graph Operations Beyond Feed",
                 fontsize=14, fontweight="bold")
    plt.tight_layout()
    save(fig, "07_graph_ops.png")


# ---------------------------------------------------------------------------
# Chart 8 — search query selectivity
# ---------------------------------------------------------------------------

def chart_08_search():
    print("[08] search selectivity")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

    queries = ["(none)", "tweet", "#common", "#moderate", "#uncommon", "#rare", "#nonexistent"]

    def lookup(rows):
        if not rows:
            return [None] * len(queries)
        by_q = {r.get("query"): _first_present(r, "median_ms") for r in rows}
        return [by_q.get(q) for q in queries]

    naive = lookup(_read_csv(jac_path(JAC_NAIVE_ROOT, "search_results")))
    new = lookup(_read_csv(jac_path(JAC_NEW_ROOT, "search_results")))
    fp = lookup(_read_csv(jac_path(JAC_FP_ROOT, "search_results")))
    sql = lookup(_read_csv(sql_path("search")))
    ht = lookup(_read_csv(ht_path("search")))
    neo = lookup(_read_csv(neo_path("search")))

    x = np.arange(len(queries))
    for vals, label in [(naive, LABEL_NAIVE), (new, LABEL_NEW), (fp, LABEL_FP),
                        (sql, LABEL_SQL), (ht, LABEL_HT), (neo, LABEL_NEO)]:
        cleaned = [(i, v) for i, v in enumerate(vals) if v is not None]
        if cleaned:
            xs = [c[0] for c in cleaned]
            ys = [c[1] for c in cleaned]
            ax1.plot(xs, ys, marker=MARKERS[label], color=COLORS[label],
                     linewidth=2, markersize=8, label=label)
    ax1.set_xticks(x)
    ax1.set_xticklabels(queries, fontsize=8, rotation=20, ha="right")
    ax1.set_ylabel("Median Latency (ms)")
    ax1.set_title("Search Latency by Query Selectivity")
    ax1.set_yscale("log")
    ax1.legend(fontsize=8)
    ax1.grid(True, alpha=0.3, which="both")

    # Composition gap panel
    jac_lo = min(v for v in (naive + new + fp) if v is not None) if any(naive + new + fp) else 0
    jac_hi = max(v for v in (naive + new + fp) if v is not None) if any(naive + new + fp) else 0
    if jac_hi > 0:
        ax2.fill_between(x, [jac_lo] * len(x), [jac_hi] * len(x),
                         alpha=0.25, color=COLORS[LABEL_NEW],
                         label=f"Jac range ({jac_lo:.0f}–{jac_hi:.0f}ms)")
    for vals, label in [(sql, LABEL_SQL), (neo, LABEL_NEO)]:
        cleaned = [(i, v) for i, v in enumerate(vals) if v is not None]
        if cleaned:
            xs = [c[0] for c in cleaned]
            ys = [c[1] for c in cleaned]
            ax2.plot(xs, ys, marker=MARKERS[label], color=COLORS[label],
                     linewidth=2, markersize=8, label=label)
    ax2.set_xticks(x)
    ax2.set_xticklabels(queries, fontsize=8, rotation=20, ha="right")
    ax2.set_ylabel("Latency (ms)")
    ax2.set_title("Composition Gap\nJac post-traversal filter vs SQL/Neo4j DB-level filter")
    ax2.set_yscale("log")
    ax2.legend(fontsize=8)
    ax2.grid(True, alpha=0.3, which="both")

    plt.suptitle("Benchmark 6: Search Query Selectivity",
                 fontsize=14, fontweight="bold")
    plt.tight_layout()
    save(fig, "08_search_selectivity.png")


# ---------------------------------------------------------------------------
# Chart 9 — cache behavior (partial warmth + temporal locality)
# ---------------------------------------------------------------------------

def chart_09_cache():
    print("[09] cache behavior")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

    # Partial warmth: Jac-only (the file partial_warmth.csv exists only for Jac variants)
    def partial_warmth(variant_root):
        rows = _read_csv(jac_path(variant_root, "cache_results", "partial_warmth.csv"))
        if not rows:
            return None
        # Scenario rows look like "Cold (baseline)", "Partial (50% overlap)",
        # "Warm (baseline)" — match by substring rather than exact equality
        # so we don't have to know the exact wording variant.
        out = {}
        for r in rows:
            state = (r.get("state") or r.get("scenario") or "").lower()
            v = _first_present(r, "median_ms")
            if v is None or not state:
                continue
            if "cold" in state:
                out["cold"] = v
            elif "partial" in state:
                out["partial"] = v
            elif "warm" in state:
                out["warm"] = v
        return out

    naive_pw = partial_warmth(JAC_NAIVE_ROOT)
    new_pw = partial_warmth(JAC_NEW_ROOT)
    fp_pw = partial_warmth(JAC_FP_ROOT)

    cache_states = ["cold", "partial", "warm"]
    state_labels = ["Cold", "Partial\n(50% overlap)", "Warm"]

    x = np.arange(len(cache_states))
    w = 0.25
    for offset, (data, label) in enumerate([
        (naive_pw, LABEL_NAIVE), (new_pw, LABEL_NEW), (fp_pw, LABEL_FP)
    ]):
        if not data:
            continue
        ys = [data.get(s, 0) for s in cache_states]
        if any(ys):
            ax1.bar(x + (offset - 1) * w, ys, w, label=label, color=COLORS[label])
    ax1.set_xticks(x)
    ax1.set_xticklabels(state_labels, fontsize=9)
    ax1.set_ylabel("Latency (ms)")
    ax1.set_title("Partial Cache Warmth\n(Jac runtime only — SQL/Neo have no app-level cache)")
    ax1.legend(fontsize=8)
    ax1.grid(True, alpha=0.3, axis="y")

    # Temporal locality
    def temporal(rows):
        if not rows:
            return [], []
        pts = []
        for r in rows:
            w = _to_float(r.get("wait_seconds"))
            v = _first_present(r, "median_ms")
            if w is not None and v is not None:
                pts.append((w, v))
        pts.sort()
        return [p[0] for p in pts], [p[1] for p in pts]

    sources = {
        LABEL_NAIVE: _read_csv(jac_path(JAC_NAIVE_ROOT, "cache_results", "temporal_locality.csv")),
        LABEL_NEW:   _read_csv(jac_path(JAC_NEW_ROOT, "cache_results", "temporal_locality.csv")),
        LABEL_FP:    _read_csv(jac_path(JAC_FP_ROOT, "cache_results", "temporal_locality.csv")),
        LABEL_SQL:   _read_csv(sql_path("cache", "temporal_locality.csv")),
        LABEL_HT:    _read_csv(ht_path("cache", "temporal_locality.csv")),
        LABEL_NEO:   _read_csv(neo_path("cache", "temporal_locality.csv")),
    }

    for label in ORDER:
        rows = sources[label]
        x, y = temporal(rows)
        if x:
            ax2.plot(x, y, marker=MARKERS[label], color=COLORS[label],
                     linewidth=2, markersize=8, label=label)
    ax2.set_xlabel("Wait Time (seconds)")
    ax2.set_ylabel("Latency (ms)")
    ax2.set_title("Temporal Locality\n(Cache decay over idle time)")
    ax2.set_yscale("log")
    ax2.legend(fontsize=8)
    ax2.grid(True, alpha=0.3, which="both")

    plt.suptitle("Benchmark 7: Cache Behavior", fontsize=14, fontweight="bold")
    plt.tight_layout()
    save(fig, "09_cache_behavior.png")


# ---------------------------------------------------------------------------
# Chart 10 — extreme case (500 fan-out, 1% selectivity)
# ---------------------------------------------------------------------------

def chart_10_extreme():
    print("[10] extreme case")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))

    target_fan = 500
    target_sel = 1

    def jac_extreme(variant_root, metric):
        rows = _read_csv(jac_path(variant_root, "eval_results_run1"))
        if not rows:
            return None
        for r in rows:
            if (_to_float(r.get("fan_out")) == target_fan
                    and round(_to_float(r.get("selectivity_pct")) or -1) == target_sel):
                return _first_present(r, metric)
        return None

    naive_lat = jac_extreme(JAC_NAIVE_ROOT, "on_median_ms")
    new_lat = jac_extreme(JAC_NEW_ROOT, "on_median_ms")
    fp_lat = jac_extreme(JAC_FP_ROOT, "on_median_ms")

    neo_pts = neo_eval(fan_filter=target_fan, sel_filter=lambda s: s == target_sel)
    neo_lat = neo_pts[0][2] if neo_pts else None

    sql_fan = sql_eval_fanout()
    sql_lat = next((v for f, v in sql_fan if f == target_fan), None)
    ht_fan = ht_eval_fanout()
    ht_lat = next((v for f, v in ht_fan if f == target_fan), None)

    impls = []
    vals = []
    for label, v in [(LABEL_NAIVE, naive_lat), (LABEL_NEW, new_lat),
                     (LABEL_FP, fp_lat), (LABEL_SQL, sql_lat),
                     (LABEL_HT, ht_lat), (LABEL_NEO, neo_lat)]:
        if v is not None:
            impls.append(label)
            vals.append(v)

    bars = ax1.bar(impls, vals, color=[COLORS[l] for l in impls])
    ax1.set_ylabel("Latency (ms) — INDEX ON")
    ax1.set_title(f"{target_fan} Fan-out, {target_sel}% Selectivity\n(Best case for topology index)")
    ax1.set_yscale("log")
    ax1.grid(True, alpha=0.3, axis="y", which="both")
    for bar, v in zip(bars, vals):
        ax1.text(bar.get_x() + bar.get_width() / 2, v * 1.3, f"{v:.1f}ms",
                 ha="center", fontsize=10, fontweight="bold")

    # Speedup panel — Jac variants only
    sp_impls = []
    sp_vals = []
    for label, root in [(LABEL_NAIVE, JAC_NAIVE_ROOT),
                        (LABEL_NEW, JAC_NEW_ROOT),
                        (LABEL_FP, JAC_FP_ROOT)]:
        sp = jac_extreme(root, "speedup")
        if sp is not None:
            sp_impls.append(label.replace(" ", "\n"))
            sp_vals.append(sp)
    bars2 = ax2.bar(sp_impls, sp_vals, color=[COLORS[l.replace("\n", " ")] for l in sp_impls])
    ax2.set_ylabel("Speedup (INDEX ON vs OFF)")
    ax2.set_title(f"Jac Speedup at Extreme Case\n({target_fan} fan-out, {target_sel}% sel)")
    ax2.grid(True, alpha=0.3, axis="y")
    for bar, v in zip(bars2, sp_vals):
        ax2.text(bar.get_x() + bar.get_width() / 2, v + max(sp_vals) * 0.02,
                 f"{v:.0f}x", ha="center", fontsize=11, fontweight="bold")

    plt.suptitle("Extreme Case: Maximum Index Benefit",
                 fontsize=14, fontweight="bold")
    plt.tight_layout()
    save(fig, "10_extreme_case.png")


# ---------------------------------------------------------------------------
# Chart 11 — overall scorecard table
# ---------------------------------------------------------------------------

def chart_11_scorecard():
    print("[11] scorecard")
    fig, ax = plt.subplots(figsize=(15, 8))

    # Compute each metric per backend, then turn into formatted strings.
    # NOTE: this is the most coupled chart — many metrics need their own
    # tiny extractor. Where a metric is undefined for a backend (e.g.,
    # speedup for SQL/Neo4j) we show "—".

    def num(x, fmt="{:.1f}"):
        return fmt.format(x) if x is not None else "—"

    # Feed speedup (best across selectivity sweep, fan_out=200)
    def best_speedup(variant_root):
        rows = _read_csv(jac_path(variant_root, "eval_results_run1"))
        if not rows:
            return None
        sps = [_to_float(r.get("speedup")) for r in rows
               if _to_float(r.get("fan_out")) == 200]
        sps = [s for s in sps if s is not None]
        return max(sps) if sps else None

    naive_sp = best_speedup(JAC_NAIVE_ROOT)
    new_sp = best_speedup(JAC_NEW_ROOT)
    fp_sp = best_speedup(JAC_FP_ROOT)

    # Feed latency at 5% sel, fan_out=200
    def lat_5pct(variant_root, metric="on_median_ms"):
        rows = _read_csv(jac_path(variant_root, "eval_results_run1"))
        if not rows:
            return None
        for r in rows:
            if (_to_float(r.get("fan_out")) == 200
                    and round(_to_float(r.get("selectivity_pct")) or -1) == 5):
                return _first_present(r, metric)
        return None

    naive_lat = lat_5pct(JAC_NAIVE_ROOT)
    new_lat = lat_5pct(JAC_NEW_ROOT)
    fp_lat = lat_5pct(JAC_FP_ROOT)

    sql_fan = sql_eval_fanout()
    sql_lat = next((v for f, v in sql_fan if f == 200), None)
    neo_pts = neo_eval(fan_filter=200, sel_filter=lambda s: round(s) == 5)
    neo_lat = neo_pts[0][2] if neo_pts else None

    # Archetype average speedup (Jac only)
    def avg_speedup(variant_root):
        rows = _read_csv(jac_path(variant_root, "archetype_results"))
        if not rows:
            return None
        sps = []
        for r in rows:
            target_scale = 0.1 if r.get("archetype") == "Lurker" else 0.5
            if _to_float(r.get("scale")) != target_scale:
                continue
            sp = _first_present(r, "speedup")
            if sp is not None:
                sps.append(sp)
        return sum(sps) / len(sps) if sps else None

    naive_arch_sp = avg_speedup(JAC_NAIVE_ROOT)
    new_arch_sp = avg_speedup(JAC_NEW_ROOT)
    fp_arch_sp = avg_speedup(JAC_FP_ROOT)

    # Throughput (read-only, max across concurrency levels)
    def best_tput(rows):
        if not rows:
            return None
        vals = [_first_present(r, "throughput_rps") for r in rows
                if r.get("mode") == "read-only"]
        vals = [v for v in vals if v is not None]
        return max(vals) if vals else None

    # p50 @ 20 concurrent (read-only)
    def p50_at_20(rows):
        if not rows:
            return None
        for r in rows:
            if r.get("mode") == "read-only" and _to_float(r.get("concurrency")) == 20:
                return _first_present(r, "p50_ms")
        return None

    naive_conc = _read_csv(jac_path(JAC_NAIVE_ROOT, "concurrent_results"))
    new_conc = _read_csv(jac_path(JAC_NEW_ROOT, "concurrent_results"))
    fp_conc = _read_csv(jac_path(JAC_FP_ROOT, "concurrent_results"))
    sql_conc = _read_csv(sql_path("concurrent"))
    neo_conc = _read_csv(neo_path("concurrent"))

    # Write latency warm (S1 self warm)
    def write_warm_s1(rows):
        if not rows:
            return None
        for r in rows:
            if "S1" in (r.get("scenario") or "") and "(cold)" not in (r.get("scenario") or ""):
                return _first_present(r, "write_median_ms")
        return None

    naive_w = _read_csv(jac_path(JAC_NAIVE_ROOT, "write_read_results"))
    new_w = _read_csv(jac_path(JAC_NEW_ROOT, "write_read_results"))
    fp_w = _read_csv(jac_path(JAC_FP_ROOT, "write_read_results"))
    sql_w = _read_csv(sql_path("write_read"))
    ht_w = _read_csv(ht_path("write_read"))
    neo_w = _read_csv(neo_path("write_read"))

    # Follow-then-read visibility (S3 / S5)
    def follow_vis(rows):
        if not rows:
            return None
        for r in rows:
            if "follow" in (r.get("scenario") or "").lower() or "S3" in (r.get("scenario") or "") or "S5" in (r.get("scenario") or ""):
                return _first_present(r, "visibility_pct")
        return None

    # Search #rare latency
    def search_rare(rows):
        if not rows:
            return None
        for r in rows:
            if r.get("query") == "#rare":
                return _first_present(r, "median_ms")
        return None

    naive_s = _read_csv(jac_path(JAC_NAIVE_ROOT, "search_results"))
    new_s = _read_csv(jac_path(JAC_NEW_ROOT, "search_results"))
    fp_s = _read_csv(jac_path(JAC_FP_ROOT, "search_results"))
    sql_s = _read_csv(sql_path("search"))
    ht_s = _read_csv(ht_path("search"))
    neo_s = _read_csv(neo_path("search"))

    dimensions = [
        "Best feed speedup (sel sweep)",
        "Feed latency @ 5% sel,\nfan-out=200 (ms)",
        "Archetype avg speedup",
        "Read-only peak throughput\n(req/s)",
        "p50 @ 20 concurrent (ms)",
        "Write latency warm S1 (ms)",
        "Follow-then-read\nvisibility (%)",
        "Search #rare (ms)",
    ]

    # Hand-tuned scorecard values — same fields as the SQL/Neo columns
    ht_conc = _read_csv(ht_path("concurrent"))
    ht_lat_5 = next((v for f, v in ht_eval_fanout() if f == 200), None)

    cells = []
    cells.append([num(naive_sp, "{:.0f}x"), num(new_sp, "{:.0f}x"),
                  num(fp_sp, "{:.0f}x"), "—", "—", "—"])
    cells.append([num(naive_lat), num(new_lat), num(fp_lat),
                  num(sql_lat), num(ht_lat_5), num(neo_lat)])
    cells.append([num(naive_arch_sp, "{:.1f}x"), num(new_arch_sp, "{:.1f}x"),
                  num(fp_arch_sp, "{:.1f}x"), "—", "—", "—"])
    cells.append([num(best_tput(naive_conc), "{:.0f}"), num(best_tput(new_conc), "{:.0f}"),
                  num(best_tput(fp_conc), "{:.0f}"), num(best_tput(sql_conc), "{:.0f}"),
                  num(best_tput(ht_conc), "{:.0f}"), num(best_tput(neo_conc), "{:.0f}")])
    cells.append([num(p50_at_20(naive_conc), "{:.0f}"), num(p50_at_20(new_conc), "{:.0f}"),
                  num(p50_at_20(fp_conc), "{:.0f}"), num(p50_at_20(sql_conc), "{:.0f}"),
                  num(p50_at_20(ht_conc), "{:.0f}"), num(p50_at_20(neo_conc), "{:.0f}")])
    cells.append([num(write_warm_s1(naive_w)), num(write_warm_s1(new_w)),
                  num(write_warm_s1(fp_w)), num(write_warm_s1(sql_w)),
                  num(write_warm_s1(ht_w)), num(write_warm_s1(neo_w))])
    cells.append([num(follow_vis(naive_w), "{:.0f}%"), num(follow_vis(new_w), "{:.0f}%"),
                  num(follow_vis(fp_w), "{:.0f}%"), num(follow_vis(sql_w), "{:.0f}%"),
                  num(follow_vis(ht_w), "{:.0f}%"), num(follow_vis(neo_w), "{:.0f}%")])
    cells.append([num(search_rare(naive_s)), num(search_rare(new_s)),
                  num(search_rare(fp_s)), num(search_rare(sql_s)),
                  num(search_rare(ht_s)), num(search_rare(neo_s))])

    col_labels = [LABEL_NAIVE, LABEL_NEW, LABEL_FP, LABEL_SQL, LABEL_HT, LABEL_NEO]
    table = ax.table(cellText=cells, rowLabels=dimensions, colLabels=col_labels,
                     cellLoc="center", loc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1, 1.8)

    # Color the column headers by backend
    for col_idx, label in enumerate(col_labels):
        cell = table[0, col_idx]
        cell.set_facecolor(COLORS[label])
        cell.set_text_props(color="white", fontweight="bold")

    # Highlight the winner per row (lowest latency wins for ms metrics,
    # highest wins for speedup/throughput/visibility)
    higher_better = {0, 2, 3, 6}  # speedup, archetype speedup, throughput, visibility
    for row_idx, row in enumerate(cells):
        nums = []
        for col_idx, txt in enumerate(row):
            try:
                v = float(txt.replace("x", "").replace("%", "").replace(",", ""))
                nums.append((v, col_idx))
            except (ValueError, AttributeError):
                continue
        if not nums:
            continue
        if row_idx in higher_better:
            winner = max(nums)[1]
        else:
            winner = min(nums)[1]
        cell = table[row_idx + 1, winner]
        cell.set_facecolor("#bbf7d0")
        cell.set_text_props(fontweight="bold")

    ax.set_title("Overall Scorecard — All 5 Implementations\n(green = best per dimension)",
                 fontsize=14, fontweight="bold", pad=20)
    ax.axis("off")
    plt.tight_layout()
    save(fig, "11_scorecard.png")


# ---------------------------------------------------------------------------
# Chart 12 — filter pushdown attribute lookups (3 panels, all backends)
# ---------------------------------------------------------------------------

def chart_12_filter_pushdown():
    print("[12] filter pushdown attribute lookups")
    fig, axes = plt.subplots(1, 3, figsize=(18, 6))

    operations = [
        ("follow_user", "follow_user\n(global Profile lookup by id)", axes[0]),
        ("like_tweet",  "like_tweet\n(global Tweet lookup by id)",   axes[1]),
        ("delete_tweet", "delete_tweet\n(owned Tweet delete by id)", axes[2]),
    ]

    sources = {
        LABEL_FP:  _read_csv(jac_path(JAC_FP_ROOT, "filter_pushdown_results")),
        LABEL_SQL: _read_csv(sql_path("filter_pushdown")),
        LABEL_HT:  _read_csv(ht_path("filter_pushdown")),
        LABEL_NEO: _read_csv(neo_path("filter_pushdown")),
    }
    # Naive_SAM and New_SAM might also have a filter_pushdown_results dir
    sources[LABEL_NAIVE] = _read_csv(jac_path(JAC_NAIVE_ROOT, "filter_pushdown_results"))
    sources[LABEL_NEW]   = _read_csv(jac_path(JAC_NEW_ROOT, "filter_pushdown_results"))

    def series(rows, op):
        if not rows:
            return [], []
        pts = []
        for r in rows:
            if r.get("operation") != op:
                continue
            n = _to_float(r.get("n"))
            v = _first_present(r, "median_ms")
            if n is not None and v is not None:
                pts.append((n, v))
        pts.sort()
        return [p[0] for p in pts], [p[1] for p in pts]

    for op, title, ax in operations:
        for label in ORDER:
            rows = sources.get(label)
            x, y = series(rows, op)
            if x:
                ax.plot(x, y, marker=MARKERS[label], color=COLORS[label],
                        linewidth=2, markersize=8, label=label)
        ax.set_xlabel("Scale (items)")
        ax.set_ylabel("Median Latency (ms)")
        ax.set_title(title)
        ax.set_yscale("log")
        ax.legend(fontsize=7)
        ax.grid(True, alpha=0.3, which="both")

    plt.suptitle("Benchmark 8: Filter Pushdown — Attribute Lookups (All Backends)",
                 fontsize=14, fontweight="bold")
    plt.tight_layout()
    save(fig, "12_filter_pushdown.png")


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def main():
    print(f"Output: {OUTPUT_DIR}/")
    charts = [
        chart_01_selectivity,
        chart_02_fanout,
        chart_03_archetype,
        chart_04_concurrent_readonly,
        chart_05_concurrent_mixed,
        chart_06_write_read,
        chart_07_graph_ops,
        chart_08_search,
        chart_09_cache,
        chart_10_extreme,
        chart_11_scorecard,
        chart_12_filter_pushdown,
    ]
    for fn in charts:
        try:
            fn()
        except Exception as exc:
            print(f"  ! {fn.__name__} failed: {type(exc).__name__}: {exc}")
            import traceback
            traceback.print_exc()
    print(f"\nDone. {len(os.listdir(OUTPUT_DIR))} files in {os.path.relpath(OUTPUT_DIR, HERE)}/")


if __name__ == "__main__":
    main()
