"""Stitch all 8 benchmark scenarios into shared-axis combined charts.

Reads CSVs from four backends and overlays them on the same axes:

  Jac OFF        New_SAM/<bench>_results/results.csv  (off_median_ms column)
  Jac ON/NewSAM  New_SAM/<bench>_results/results.csv  (on_median_ms or median_ms)
  SQLAlchemy     SQLAlchemy_results/<bench>_results/results.csv
  Neo4j          (this folder) neo4j_<bench>_results/results.csv

Each combined chart directly visualizes the thesis:

    Jac lets you write graph code without manually defining schemas, indexes,
    or query plans. With topology indexing + filter pushdown you don't pay
    for that abstraction — Jac ON sits on or below the SQLAlchemy and Neo4j
    floors, while Jac OFF (the pre-pushdown regression) is way up high.

Eight scenarios are emitted (when their CSVs are available):

  1. filter_pushdown   line chart per operation
  2. evaluation        latency vs selectivity + latency vs fan-out
  3. archetypes        bar chart per archetype
  4. cache             temporal-locality line chart
  5. concurrent        throughput / p50 / p95 panels
  6. graph_ops         bar chart per operation
  7. search            latency vs selectivity (one curve per backend)
  8. write_read        bar chart per scenario (write + read latency)

Missing sources are silently skipped. Schema variations are handled with
fallback column lookups (e.g. cold_median_ms -> median_ms) so partial CSVs
still slot into the right curve.

Usage:
    python generate_combined_charts.py
"""

import argparse
import csv
import os
import sys


parser = argparse.ArgumentParser(description="Combined Jac/SQLAlchemy/Neo4j charts")
parser.add_argument("--jac-root",
                    default="../../littleX-benchmarks",
                    help="Root that holds New_SAM/, Naive_SAM/, Filter_Pushdown/")
parser.add_argument("--sql-root",
                    default="../../littleX_sqlalchemy/benchmarks/Postgres_K8s_results",
                    help="Root of SQLAlchemy CSVs (default: today's K8s fair-ORM run)")
parser.add_argument("--neo-root",
                    default=".",
                    help="Root of Neo4j CSVs (this folder)")
parser.add_argument("--output", default="../../combined_charts",
                    help="Where to write the 8 PNGs (default: repo root /combined_charts)")
args = parser.parse_args()

os.makedirs(args.output, exist_ok=True)


# ---------------------------------------------------------------------------
# Backend visual identity
# ---------------------------------------------------------------------------

JAC_OFF_LABEL = "Jac OFF (pre-pushdown)"
JAC_ON_LABEL = "Jac ON (New SAM)"
SQL_LABEL = "SQLAlchemy"
NEO_LABEL = "Neo4j"

COLORS = {
    JAC_OFF_LABEL: "#ef4444",   # red
    JAC_ON_LABEL:  "#22c55e",   # green
    SQL_LABEL:     "#3b82f6",   # blue
    NEO_LABEL:     "#9333ea",   # purple
}
MARKERS = {
    JAC_OFF_LABEL: "x",
    JAC_ON_LABEL:  "o",
    SQL_LABEL:     "s",
    NEO_LABEL:     "^",
}
ORDER = [JAC_OFF_LABEL, JAC_ON_LABEL, SQL_LABEL, NEO_LABEL]


# ---------------------------------------------------------------------------
# CSV helpers
# ---------------------------------------------------------------------------

def _read_csv(path):
    """Defensive CSV reader: tolerates leading comment lines and missing files.

    NOTE: only strips '#' lines BEFORE the first non-comment line. Some CSVs
    (notably the search bench) contain hashtag values like '#common' as
    legitimate data, and treating those as comments would silently drop ~5/7
    of every search backend's data.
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
        in_header = False  # any further '#' lines are real data

    if not cleaned:
        return None
    return list(csv.DictReader(cleaned))


def _to_float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _first_present(row, *keys):
    """Return the first non-empty value among the listed columns."""
    for k in keys:
        if k in row and row[k] not in (None, "", "None"):
            v = _to_float(row[k])
            if v is not None:
                return v
    return None


# Path templates
def jac_path(bench, file="results.csv"):
    return os.path.join(args.jac_root, "New_SAM", f"{bench}_results", file)


def jac_fp_path():
    return os.path.join(args.jac_root, "Filter_Pushdown",
                        "filter_pushdown_results", "results.csv")


def jac_eval_path():
    return os.path.join(args.jac_root, "Filter_Pushdown",
                        "eval_results_run1", "results.csv")


# Per-backend subdirectory naming. The bench scripts each picked their own
# convention for the output folder name; this map normalizes them so the
# canonical bench name (filter_pushdown / evaluation / archetypes / cache /
# concurrent / graph_ops / search / write_read) is what every chart asks for
# and the right per-backend subdir is looked up here.
SQL_DIR = {
    "filter_pushdown": "filter_pushdown",
    "evaluation":      "evaluation",
    "archetypes":      "archetypes",
    "cache":           "cache",
    "concurrent":      "concurrent",
    "graph_ops":       "graph_ops",
    "search":          "search",
    "write_read":      "write_read",
}
NEO_DIR = {
    "filter_pushdown": "neo4j_filter_pushdown_results",
    "evaluation":      "neo4j_eval_results",       # truncated to "eval" by neo4j_evaluation.py
    "archetypes":      "neo4j_archetype_results",  # singular by neo4j_archetypes.py
    "cache":           "neo4j_cache_results",
    "concurrent":      "neo4j_concurrent_results",
    "graph_ops":       "neo4j_graph_ops_results",
    "search":          "neo4j_search_results",
    "write_read":      "neo4j_write_read_results",
}


def sql_path(bench, file="results.csv"):
    return os.path.join(args.sql_root, SQL_DIR[bench], file)


def neo_path(bench, file="results.csv"):
    return os.path.join(args.neo_root, NEO_DIR[bench], file)


# ---------------------------------------------------------------------------
# 1. Filter pushdown — three single-curve backends per scenario
# ---------------------------------------------------------------------------

def chart_filter_pushdown(plt):
    sources = {
        JAC_ON_LABEL: _read_csv(jac_fp_path()),
        SQL_LABEL: _read_csv(sql_path("filter_pushdown")),
        NEO_LABEL: _read_csv(neo_path("filter_pushdown")),
    }
    sources = {k: v for k, v in sources.items() if v}
    if not sources:
        print("  filter_pushdown: no sources, skipping")
        return

    operations = [
        ("follow_user", "follow_user\n(global Profile lookup by id)"),
        ("like_tweet", "like_tweet\n(global Tweet lookup by id)"),
        ("delete_tweet", "delete_tweet\n(owned Tweet delete by id)"),
    ]

    fig, axes = plt.subplots(1, 3, figsize=(18, 5.5))
    for ax, (op, title) in zip(axes, operations):
        for label in ORDER:
            rows = sources.get(label)
            if not rows:
                continue
            pts = []
            for r in rows:
                if r.get("operation") != op:
                    continue
                n = _to_float(r.get("n"))
                med = _first_present(r, "median_ms")
                if n is not None and med is not None:
                    pts.append((n, med))
            if not pts:
                continue
            pts.sort()
            x = [p[0] for p in pts]
            y = [p[1] for p in pts]
            ax.plot(x, y, marker=MARKERS[label], color=COLORS[label],
                    linewidth=2, markersize=8, label=label)
        ax.set_xlabel("Scale (items)")
        ax.set_ylabel("Median Latency (ms)")
        ax.set_title(title)
        ax.set_yscale("log")
        ax.grid(True, alpha=0.3, which="both")
        ax.legend()

    fig.suptitle("Filter Pushdown — Jac vs SQLAlchemy vs Neo4j",
                 fontsize=13, fontweight="bold")
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    out = os.path.join(args.output, "1_filter_pushdown.png")
    plt.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  -> {out}  ({', '.join(sources.keys())})")


# ---------------------------------------------------------------------------
# 2. Topology evaluation — Jac OFF/ON vs Neo4j across selectivity & fan-out
# ---------------------------------------------------------------------------

def chart_evaluation(plt):
    jac = _read_csv(jac_eval_path())
    neo = _read_csv(neo_path("evaluation", "neo4j_results.csv"))
    # SQLAlchemy bench_evaluation.py measures a DIFFERENT axis than the Jac
    # and Neo4j topology index sweeps: it varies fan_out at fixed
    # tweets_per_followee=3 (so each row is "load_feed latency at this
    # fan-out"). It has no selectivity column, so we can only overlay it
    # on Panel 2 (latency vs fan-out) — Panel 1 (selectivity sweep) is
    # left as Jac+Neo4j only.
    sql = _read_csv(sql_path("evaluation"))

    if not jac and not neo and not sql:
        print("  evaluation: no sources, skipping")
        return

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5.5))

    def jac_series(metric, fan_filter=None, sel_filter=None, key_fn=None):
        if not jac:
            return [], []
        pts = []
        for r in jac:
            fan = _to_float(r.get("fan_out"))
            sel = _to_float(r.get("selectivity_pct"))
            if fan_filter is not None and fan != fan_filter:
                continue
            if sel_filter is not None and not sel_filter(sel):
                continue
            v = _to_float(r.get(metric))
            k = key_fn(r)
            if k is not None and v is not None:
                pts.append((k, v))
        pts.sort()
        return [p[0] for p in pts], [p[1] for p in pts]

    def neo_series(fan_filter=None, sel_filter=None, key_fn=None):
        if not neo:
            return [], []
        pts = []
        for r in neo:
            fan = _to_float(r.get("fan_out"))
            sel = _to_float(r.get("selectivity_pct"))
            if fan_filter is not None and fan != fan_filter:
                continue
            if sel_filter is not None and not sel_filter(sel):
                continue
            v = _to_float(r.get("neo4j_median_ms"))
            k = key_fn(r)
            if k is not None and v is not None:
                pts.append((k, v))
        pts.sort()
        return [p[0] for p in pts], [p[1] for p in pts]

    sel_key = lambda r: _to_float(r.get("selectivity_pct"))
    fan_key = lambda r: _to_float(r.get("fan_out"))
    sel_5 = lambda s: s is not None and 4 <= s <= 6

    # Panel 1: Latency vs selectivity at fan_out=200
    for metric, label in [("off_median_ms", JAC_OFF_LABEL),
                          ("on_median_ms",  JAC_ON_LABEL)]:
        x, y = jac_series(metric, fan_filter=200, key_fn=sel_key)
        if x:
            ax1.plot(x, y, marker=MARKERS[label], color=COLORS[label],
                     linewidth=2, markersize=8, label=label)
    x, y = neo_series(fan_filter=200, key_fn=sel_key)
    if x:
        ax1.plot(x, y, marker=MARKERS[NEO_LABEL], color=COLORS[NEO_LABEL],
                 linewidth=2, markersize=8, label=NEO_LABEL)
    ax1.set_xlabel("Selectivity (%)")
    ax1.set_ylabel("Median Latency (ms)")
    ax1.set_title("Latency vs Selectivity (fan-out = 200)")
    ax1.set_yscale("log")
    ax1.grid(True, alpha=0.3, which="both")
    ax1.legend()

    # Panel 2: Latency vs fan-out at ~5% selectivity
    for metric, label in [("off_median_ms", JAC_OFF_LABEL),
                          ("on_median_ms",  JAC_ON_LABEL)]:
        x, y = jac_series(metric, sel_filter=sel_5, key_fn=fan_key)
        if x:
            ax2.plot(x, y, marker=MARKERS[label], color=COLORS[label],
                     linewidth=2, markersize=8, label=label)
    x, y = neo_series(sel_filter=sel_5, key_fn=fan_key)
    if x:
        ax2.plot(x, y, marker=MARKERS[NEO_LABEL], color=COLORS[NEO_LABEL],
                 linewidth=2, markersize=8, label=NEO_LABEL)
    # SQLAlchemy fan-out series: pull (fan_out, median_ms) directly. The SQL
    # eval CSV has fan_out as a column and median_ms as the latency, with
    # tweets_per_followee fixed at 3 — so it sits on the fan-out axis even
    # though it does NOT split by selectivity the way the Jac/Neo4j sweeps do.
    if sql:
        sql_pts = []
        for r in sql:
            f = _to_float(r.get("fan_out"))
            v = _to_float(r.get("median_ms"))
            if f is not None and v is not None:
                sql_pts.append((f, v))
        sql_pts.sort()
        if sql_pts:
            sql_x = [p[0] for p in sql_pts]
            sql_y = [p[1] for p in sql_pts]
            ax2.plot(sql_x, sql_y,
                     marker=MARKERS[SQL_LABEL], color=COLORS[SQL_LABEL],
                     linewidth=2, markersize=8,
                     label=f"{SQL_LABEL} (tweets/followee=3)")
    ax2.set_xlabel("Fan-out (total outgoing edges)")
    ax2.set_ylabel("Median Latency (ms)")
    ax2.set_title("Latency vs Fan-out (Jac/Neo4j ~5% sel · SQL fixed tweets/followee=3)")
    ax2.set_yscale("log")
    ax2.grid(True, alpha=0.3, which="both")
    ax2.legend(fontsize=8)

    fig.suptitle("Topology Index / Load Feed — Jac OFF vs Jac ON vs SQLAlchemy vs Neo4j",
                 fontsize=13, fontweight="bold")
    plt.tight_layout(rect=[0, 0, 1, 0.95])
    out = os.path.join(args.output, "2_evaluation.png")
    plt.savefig(out, dpi=150)
    plt.close(fig)
    sources = [s for s, has in [("Jac", bool(jac)),
                                 ("SQLAlchemy", bool(sql)),
                                 ("Neo4j", bool(neo))] if has]
    print(f"  -> {out}  ({', '.join(sources)})")


# ---------------------------------------------------------------------------
# 3. Archetypes — bar chart per archetype, grouped by backend
# ---------------------------------------------------------------------------

def chart_archetypes(plt):
    import numpy as np
    jac = _read_csv(jac_path("archetype"))
    sql = _read_csv(sql_path("archetypes"))
    neo = _read_csv(neo_path("archetypes"))

    if not (jac or sql or neo):
        print("  archetypes: no sources, skipping")
        return

    # Use scale=0.5 (the larger scale) for the chart
    target_scale = 0.5

    # Discover archetype order from whichever source we have first
    archetype_order = []
    for src in (jac, sql, neo):
        if src:
            for r in src:
                if _to_float(r.get("scale")) == target_scale:
                    name = r.get("archetype")
                    if name and name not in archetype_order:
                        archetype_order.append(name)
            break

    def extract(rows, off=False):
        if not rows:
            return {}
        out = {}
        for r in rows:
            if _to_float(r.get("scale")) != target_scale:
                continue
            name = r.get("archetype")
            if off:
                v = _first_present(r, "off_median_ms")
            else:
                v = _first_present(r, "on_median_ms", "median_ms")
            if name and v is not None:
                out[name] = v
        return out

    series = {
        JAC_OFF_LABEL: extract(jac, off=True),
        JAC_ON_LABEL:  extract(jac, off=False),
        SQL_LABEL:     extract(sql),
        NEO_LABEL:     extract(neo),
    }
    series = {k: v for k, v in series.items() if v}

    fig, ax = plt.subplots(figsize=(13, 6))
    n_groups = len(archetype_order)
    n_series = len(series)
    width = 0.8 / max(n_series, 1)
    x_pos = np.arange(n_groups)

    for i, label in enumerate(ORDER):
        if label not in series:
            continue
        data = series[label]
        ys = [data.get(a, 0) for a in archetype_order]
        offset = (i - n_series / 2 + 0.5) * width
        bars = ax.bar(x_pos + offset, ys, width, label=label,
                      color=COLORS[label])
        for bar, v in zip(bars, ys):
            if v > 0:
                ax.text(bar.get_x() + bar.get_width() / 2, v + 1,
                        f"{v:.0f}", ha="center", fontsize=7)

    ax.set_xticks(x_pos)
    ax.set_xticklabels(archetype_order, rotation=20, ha="right")
    ax.set_ylabel("Median load_feed Latency (ms)")
    ax.set_title(f"Archetype load_feed latency (scale={target_scale}x)")
    ax.set_yscale("log")
    ax.grid(True, alpha=0.3, axis="y", which="both")
    ax.legend()

    plt.tight_layout()
    out = os.path.join(args.output, "3_archetypes.png")
    plt.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  -> {out}  ({', '.join(series.keys())})")


# ---------------------------------------------------------------------------
# 4. Cache temporal locality
# ---------------------------------------------------------------------------

def chart_cache(plt):
    jac = _read_csv(jac_path("cache", "temporal_locality.csv"))
    sql = _read_csv(sql_path("cache", "temporal_locality.csv"))
    neo = _read_csv(neo_path("cache", "temporal_locality.csv"))

    series = {}
    for label, rows in [(JAC_ON_LABEL, jac), (SQL_LABEL, sql), (NEO_LABEL, neo)]:
        if not rows:
            continue
        pts = []
        for r in rows:
            w = _to_float(r.get("wait_seconds"))
            v = _to_float(r.get("median_ms"))
            if w is not None and v is not None:
                pts.append((w, v))
        if pts:
            pts.sort()
            series[label] = ([p[0] for p in pts], [p[1] for p in pts])

    if not series:
        print("  cache: no sources, skipping")
        return

    fig, ax = plt.subplots(figsize=(10, 5.5))
    for label in ORDER:
        if label not in series:
            continue
        x, y = series[label]
        ax.plot(x, y, marker=MARKERS[label], color=COLORS[label],
                linewidth=2, markersize=8, label=label)
    ax.set_xlabel("Idle wait before query (s)")
    ax.set_ylabel("Median Latency (ms)")
    ax.set_title("Temporal Locality — feed latency after idle wait")
    ax.set_yscale("log")
    ax.grid(True, alpha=0.3, which="both")
    ax.legend()

    plt.tight_layout()
    out = os.path.join(args.output, "4_cache.png")
    plt.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  -> {out}  ({', '.join(series.keys())})")


# ---------------------------------------------------------------------------
# 5. Concurrent — throughput / p50 / p95 panels
# ---------------------------------------------------------------------------

def chart_concurrent(plt):
    jac = _read_csv(jac_path("concurrent"))
    sql = _read_csv(sql_path("concurrent"))
    neo = _read_csv(neo_path("concurrent"))

    sources = {
        JAC_ON_LABEL: jac,
        SQL_LABEL: sql,
        NEO_LABEL: neo,
    }
    sources = {k: v for k, v in sources.items() if v}
    if not sources:
        print("  concurrent: no sources, skipping")
        return

    fig, axes = plt.subplots(1, 3, figsize=(18, 5.5))

    def get_series(rows, mode, metric):
        pts = []
        for r in rows:
            if r.get("mode") != mode:
                continue
            c = _to_float(r.get("concurrency"))
            v = _to_float(r.get(metric))
            if c is not None and v is not None:
                pts.append((c, v))
        pts.sort()
        return [p[0] for p in pts], [p[1] for p in pts]

    # Use read-only mode for the cleanest comparison
    mode = "read-only"
    for ax, metric, title, ylabel in [
        (axes[0], "throughput_rps", "Throughput", "req/s"),
        (axes[1], "p50_ms", "p50 latency", "ms"),
        (axes[2], "p95_ms", "p95 latency", "ms"),
    ]:
        for label in ORDER:
            rows = sources.get(label)
            if not rows:
                continue
            x, y = get_series(rows, mode, metric)
            if not x:
                continue
            ax.plot(x, y, marker=MARKERS[label], color=COLORS[label],
                    linewidth=2, markersize=8, label=label)
        ax.set_xlabel("Concurrency")
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.grid(True, alpha=0.3)
        ax.legend()
        if metric != "throughput_rps":
            ax.set_yscale("log")

    fig.suptitle(f"Concurrent load — {mode}", fontsize=13, fontweight="bold")
    plt.tight_layout(rect=[0, 0, 1, 0.95])
    out = os.path.join(args.output, "5_concurrent.png")
    plt.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  -> {out}  ({', '.join(sources.keys())})")


# ---------------------------------------------------------------------------
# 6. Graph ops — bar chart per (operation, parameter)
# ---------------------------------------------------------------------------

def chart_graph_ops(plt):
    import numpy as np
    jac = _read_csv(jac_path("graph_ops"))
    sql = _read_csv(sql_path("graph_ops"))
    neo = _read_csv(neo_path("graph_ops"))

    if not (jac or sql or neo):
        print("  graph_ops: no sources, skipping")
        return

    # Discover (operation, parameter) keys from whichever source we have first
    keys = []
    for src in (sql, neo, jac):
        if src:
            for r in src:
                k = (r.get("operation"), r.get("parameter"))
                if k not in keys and k[0]:
                    keys.append(k)
            break

    def extract(rows):
        if not rows:
            return {}
        out = {}
        for r in rows:
            k = (r.get("operation"), r.get("parameter"))
            v = _first_present(r, "warm_median_ms", "median_ms")
            if v is not None:
                out[k] = v
        return out

    series = {
        JAC_ON_LABEL: extract(jac),
        SQL_LABEL: extract(sql),
        NEO_LABEL: extract(neo),
    }
    series = {k: v for k, v in series.items() if v}

    fig, ax = plt.subplots(figsize=(13, 6))
    n_groups = len(keys)
    n_series = len(series)
    width = 0.8 / max(n_series, 1)
    x_pos = np.arange(n_groups)
    labels_x = [f"{k[0]}\n{k[1]}" for k in keys]

    for i, label in enumerate(ORDER):
        if label not in series:
            continue
        data = series[label]
        ys = [data.get(k, 0) for k in keys]
        offset = (i - n_series / 2 + 0.5) * width
        bars = ax.bar(x_pos + offset, ys, width, label=label,
                      color=COLORS[label])
        for bar, v in zip(bars, ys):
            if v > 0:
                ax.text(bar.get_x() + bar.get_width() / 2, v + 0.5,
                        f"{v:.1f}", ha="center", fontsize=7)

    ax.set_xticks(x_pos)
    ax.set_xticklabels(labels_x, rotation=15, ha="right", fontsize=9)
    ax.set_ylabel("Median Latency (ms)")
    ax.set_title("Graph operations — get_profile sweep + delete_tweet")
    ax.set_yscale("log")
    ax.grid(True, alpha=0.3, axis="y", which="both")
    ax.legend()

    plt.tight_layout()
    out = os.path.join(args.output, "6_graph_ops.png")
    plt.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  -> {out}  ({', '.join(series.keys())})")


# ---------------------------------------------------------------------------
# 7. Search — selectivity sweep
# ---------------------------------------------------------------------------

def chart_search(plt):
    jac = _read_csv(jac_path("search"))
    sql = _read_csv(sql_path("search"))
    neo = _read_csv(neo_path("search"))

    sources = {
        JAC_ON_LABEL: jac,
        SQL_LABEL: sql,
        NEO_LABEL: neo,
    }
    sources = {k: v for k, v in sources.items() if v}
    if not sources:
        print("  search: no sources, skipping")
        return

    # Order queries by avg_result_count (selectivity), most selective last
    order_source = next(iter(sources.values()))
    queries_sorted = sorted(
        order_source,
        key=lambda r: _to_float(r.get("avg_result_count")) or 0,
        reverse=True,
    )
    query_order = [r["query"] for r in queries_sorted]

    fig, ax = plt.subplots(figsize=(13, 6))
    import numpy as np
    n_groups = len(query_order)
    n_series = len(sources)
    width = 0.8 / max(n_series, 1)
    x_pos = np.arange(n_groups)

    for i, label in enumerate(ORDER):
        rows = sources.get(label)
        if not rows:
            continue
        by_query = {r["query"]: _to_float(r.get("median_ms")) for r in rows}
        ys = [by_query.get(q, 0) or 0 for q in query_order]
        offset = (i - n_series / 2 + 0.5) * width
        bars = ax.bar(x_pos + offset, ys, width, label=label,
                      color=COLORS[label])
        for bar, v in zip(bars, ys):
            if v > 0:
                ax.text(bar.get_x() + bar.get_width() / 2, v * 1.05,
                        f"{v:.1f}", ha="center", fontsize=7)

    ax.set_xticks(x_pos)
    ax.set_xticklabels(query_order, rotation=20, ha="right", fontsize=9)
    ax.set_ylabel("Median Latency (ms)")
    ax.set_title("Search query — latency vs selectivity")
    ax.set_yscale("log")
    ax.grid(True, alpha=0.3, axis="y", which="both")
    ax.legend()

    plt.tight_layout()
    out = os.path.join(args.output, "7_search.png")
    plt.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  -> {out}  ({', '.join(sources.keys())})")


# ---------------------------------------------------------------------------
# 8. Write-read visibility (write+read latency per scenario)
# ---------------------------------------------------------------------------

def chart_write_read(plt):
    import numpy as np
    jac = _read_csv(jac_path("write_read"))
    sql = _read_csv(sql_path("write_read"))
    neo = _read_csv(neo_path("write_read"))

    if not (jac or sql or neo):
        print("  write_read: no sources, skipping")
        return

    def short_name(scenario):
        # Normalize "S1: Self write-read (warm)" -> "S1"
        return scenario.split(":")[0].strip()

    def extract(rows):
        if not rows:
            return {}
        out = {}
        for r in rows:
            sc = short_name(r.get("scenario", ""))
            wm = _first_present(r, "write_median_ms")
            rm = _first_present(r, "read_median_ms")
            if sc and wm is not None and rm is not None:
                # If duplicate (warm/cold variants), keep the first one only.
                if sc not in out:
                    out[sc] = (wm, rm)
        return out

    series = {
        JAC_ON_LABEL: extract(jac),
        SQL_LABEL: extract(sql),
        NEO_LABEL: extract(neo),
    }
    series = {k: v for k, v in series.items() if v}
    if not series:
        print("  write_read: no parseable rows, skipping")
        return

    # Use SQLAlchemy/Neo4j scenario keys (S1/S2/S3) as the canonical x-axis
    canonical_keys = ["S1", "S2", "S3"]

    fig, (ax_w, ax_r) = plt.subplots(1, 2, figsize=(15, 5.5))
    n_series = len(series)
    width = 0.8 / max(n_series, 1)
    x_pos = np.arange(len(canonical_keys))

    for i, label in enumerate(ORDER):
        if label not in series:
            continue
        data = series[label]
        writes = [data.get(k, (0, 0))[0] for k in canonical_keys]
        reads = [data.get(k, (0, 0))[1] for k in canonical_keys]
        offset = (i - n_series / 2 + 0.5) * width
        ax_w.bar(x_pos + offset, writes, width, label=label, color=COLORS[label])
        ax_r.bar(x_pos + offset, reads, width, label=label, color=COLORS[label])

    for ax, title, ylabel in [
        (ax_w, "Write median latency", "ms"),
        (ax_r, "Read median latency", "ms"),
    ]:
        ax.set_xticks(x_pos)
        ax.set_xticklabels(["S1: Self", "S2: Cross-user", "S3: Follow-then-read"],
                           rotation=10, ha="right", fontsize=9)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.set_yscale("log")
        ax.grid(True, alpha=0.3, axis="y", which="both")
        ax.legend()

    fig.suptitle("Write-then-read latency", fontsize=13, fontweight="bold")
    plt.tight_layout(rect=[0, 0, 1, 0.95])
    out = os.path.join(args.output, "8_write_read.png")
    plt.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  -> {out}  ({', '.join(series.keys())})")


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

CHARTS = [
    ("filter_pushdown", chart_filter_pushdown),
    ("evaluation",      chart_evaluation),
    ("archetypes",      chart_archetypes),
    ("cache",           chart_cache),
    ("concurrent",      chart_concurrent),
    ("graph_ops",       chart_graph_ops),
    ("search",          chart_search),
    ("write_read",      chart_write_read),
]


def main():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib is required. pip install matplotlib")
        sys.exit(1)

    print(f"Combined chart output: {args.output}/")
    for name, fn in CHARTS:
        print(f"[{name}]")
        try:
            fn(plt)
        except Exception as exc:  # noqa: BLE001
            print(f"  ! {name} failed: {type(exc).__name__}: {exc}")
    print("Done.")


if __name__ == "__main__":
    main()
