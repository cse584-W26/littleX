"""Generate the 6 selected paper charts with the new label scheme.

Selected charts:
  1. Selectivity sweep             (was chart 01)
  2. Fan-out sweep                 (was chart 02)
  3. Archetype sweep               (was chart 03)
  4. Write-then-read + visibility  (was chart 06)
  5. get_profile                   (split from chart 07)
  6. delete_tweet                  (split from chart 07)

Backends shown:
  - Naive AM                        (was "Naive SAM")
  - Enhanced AM + Filter Pushdown   (was "Filter Pushdown")
  - SQLAlchemy                      (Postgres + ORM)
  - PG hand-tuned                   (Postgres + raw SQL)
  - Neo4j

The "New SAM" variant is intentionally dropped from this set.

Output: selected_charts/  (six PNGs).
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
OUTPUT_DIR = os.path.join(HERE, "selected_charts")
os.makedirs(OUTPUT_DIR, exist_ok=True)

JAC_NAIVE_ROOT = os.path.join(HERE, "Naive_SAM")
JAC_FP_ROOT    = os.path.join(HERE, "Filter_Pushdown")
SQL_ROOT       = os.path.join(HERE, "..", "littleX_sqlalchemy", "benchmarks", "Postgres_K8s_results")
HT_ROOT        = os.path.join(HERE, "..", "littleX_postgres_handtuned", "benchmarks", "Postgres_handtuned_K8s_results")
NEO_ROOT       = os.path.join(HERE, "Neo4j")

# Renamed labels
LABEL_NAIVE = "Naive AM"
LABEL_FP    = "Enhanced AM + Filter Pushdown"
LABEL_SQL   = "SQLAlchemy"
LABEL_HT    = "PG hand-tuned"
LABEL_NEO   = "Neo4j"

COLORS = {
    LABEL_NAIVE: "#ef4444",   # red
    LABEL_FP:    "#2563eb",   # blue
    LABEL_SQL:   "#f59e0b",   # amber
    LABEL_HT:    "#0f766e",   # teal
    LABEL_NEO:   "#9333ea",   # purple
}
MARKERS = {
    LABEL_NAIVE: "o",
    LABEL_FP:    "^",
    LABEL_SQL:   "D",
    LABEL_HT:    "P",
    LABEL_NEO:   "v",
}
ORDER = [LABEL_NAIVE, LABEL_FP, LABEL_SQL, LABEL_HT, LABEL_NEO]

# Global rcParams: bigger fonts, cleaner look
plt.rcParams.update({
    "font.size":         11,
    "axes.titlesize":    13,
    "axes.titleweight":  "bold",
    "axes.labelsize":    11,
    "xtick.labelsize":   10,
    "ytick.labelsize":   10,
    "legend.fontsize":   10,
    "figure.titlesize":  15,
    "figure.titleweight":"bold",
    "axes.spines.top":   False,
    "axes.spines.right": False,
})


# ---------------------------------------------------------------------------
# Tolerant CSV reader (same logic as v2 generator)
# ---------------------------------------------------------------------------

def _read_csv(path):
    if not path or not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        raw = f.readlines()
    cleaned, in_header = [], True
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


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _first(row, *keys):
    for k in keys:
        if k in row and row[k] not in (None, "", "None"):
            v = _f(row[k])
            if v is not None:
                return v
    return None


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------

def jac_path(root, bench_dir, file="results.csv"):
    return os.path.join(root, bench_dir, file)

def sql_path(b, file="results.csv"):
    return os.path.join(SQL_ROOT, b, file)

def ht_path(b, file="results.csv"):
    return os.path.join(HT_ROOT, b, file)

NEO_DIR = {
    "evaluation":  "neo4j_eval_results",
    "archetypes":  "neo4j_archetype_results",
    "graph_ops":   "neo4j_graph_ops_results",
    "write_read":  "neo4j_write_read_results",
}

def neo_path(canonical, file="results.csv"):
    return os.path.join(NEO_ROOT, NEO_DIR[canonical], file)


def save(fig, name):
    p = os.path.join(OUTPUT_DIR, name)
    fig.savefig(p, dpi=160, bbox_inches="tight")
    plt.close(fig)
    print(f"  -> {os.path.relpath(p, HERE)}")


def _annotate_bars(ax, bars, fmt="{:.1f}", dy_factor=1.04, fontsize=8):
    for b in bars:
        h = b.get_height()
        if h is None or h <= 0:
            continue
        ax.text(b.get_x() + b.get_width() / 2, h * dy_factor, fmt.format(h),
                ha="center", va="bottom", fontsize=fontsize, fontweight="bold")


# ---------------------------------------------------------------------------
# Eval-CSV extractors
# ---------------------------------------------------------------------------

def jac_eval_rows(variant_root):
    return _read_csv(jac_path(variant_root, "eval_results_run1")) or []

def jac_eval_points(variant_root, fan_filter=None, sel_filter=None, metric="on_median_ms"):
    pts = []
    for r in jac_eval_rows(variant_root):
        fan = _f(r.get("fan_out"))
        sel = _f(r.get("selectivity_pct"))
        if fan_filter is not None and fan != fan_filter:
            continue
        if sel_filter is not None and not sel_filter(sel):
            continue
        v = _f(r.get(metric))
        if v is not None and fan is not None and sel is not None:
            pts.append((sel, fan, v))
    return pts

def neo_eval_points(fan_filter=None, sel_filter=None):
    rows = _read_csv(neo_path("evaluation", "neo4j_results.csv")) or []
    pts = []
    for r in rows:
        fan = _f(r.get("fan_out"))
        sel = _f(r.get("selectivity_pct"))
        if fan_filter is not None and fan != fan_filter:
            continue
        if sel_filter is not None and not sel_filter(sel):
            continue
        v = _f(r.get("neo4j_median_ms"))
        if v is not None and fan is not None and sel is not None:
            pts.append((sel, fan, v))
    return pts

def _eval_fanout_for_path(path):
    rows = _read_csv(path) or []
    pts = []
    for r in rows:
        fan = _f(r.get("fan_out"))
        v = _f(r.get("median_ms"))
        if fan is not None and v is not None:
            pts.append((fan, v))
    pts.sort()
    return pts

def sql_eval_fanout():
    return _eval_fanout_for_path(sql_path("evaluation"))

def ht_eval_fanout():
    return _eval_fanout_for_path(ht_path("evaluation"))


# ---------------------------------------------------------------------------
# Chart 1 — Selectivity sweep (fan_out = 200)
# ---------------------------------------------------------------------------

def chart_selectivity():
    print("[1] selectivity sweep")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6))

    sels = [50, 20, 10, 5, 2]

    def lat_at_sel(root):
        pts = jac_eval_points(root, fan_filter=200)
        by_sel = {round(s): v for s, _, v in pts}
        return [by_sel.get(s) for s in sels]

    naive = lat_at_sel(JAC_NAIVE_ROOT)
    fp    = lat_at_sel(JAC_FP_ROOT)

    neo_pts = neo_eval_points(fan_filter=200)
    neo_by_sel = {round(s): v for s, _, v in neo_pts}
    neo = [neo_by_sel.get(s) for s in sels]

    sql_at_200 = next((v for f, v in sql_eval_fanout() if f == 200), None)
    ht_at_200  = next((v for f, v in ht_eval_fanout()  if f == 200), None)

    x = np.arange(len(sels))
    w = 0.26
    n_bars = 3

    def plot_group(idx, vals, label):
        offset = (idx - n_bars / 2 + 0.5) * w
        cleaned = [(i, v) for i, v in enumerate(vals) if v is not None and v > 0]
        if not cleaned:
            return
        xs = [i + offset for i, _ in cleaned]
        ys = [v for _, v in cleaned]
        bars = ax1.bar(xs, ys, w, label=label, color=COLORS[label],
                       edgecolor="white", linewidth=0.5)
        _annotate_bars(ax1, bars, fmt="{:.2f}", fontsize=7)

    plot_group(0, naive, LABEL_NAIVE)
    plot_group(1, fp,    LABEL_FP)
    plot_group(2, neo,   LABEL_NEO)

    if sql_at_200 is not None:
        ax1.axhline(sql_at_200, color=COLORS[LABEL_SQL], linestyle="--",
                    linewidth=2, label=f"{LABEL_SQL} ({sql_at_200:.0f}ms @ fan=200)")
    if ht_at_200 is not None:
        ax1.axhline(ht_at_200, color=COLORS[LABEL_HT], linestyle=":",
                    linewidth=2, label=f"{LABEL_HT} ({ht_at_200:.0f}ms @ fan=200)")

    ax1.set_xticks(x)
    ax1.set_xticklabels([f"{s}%" for s in sels])
    ax1.set_xlabel("Selectivity (% of edges that are tweets)")
    ax1.set_ylabel("Median load_feed latency (ms)")
    ax1.set_title("Latency vs Selectivity (fan-out = 200)")
    ax1.set_yscale("log")
    ax1.legend(fontsize=8, loc="upper right")
    ax1.grid(True, alpha=0.3, axis="y", which="both")

    # Speedup panel — Jac OFF/ON only
    def jac_speedup(root):
        rows = jac_eval_rows(root)
        by_sel = {}
        for r in rows:
            if _f(r.get("fan_out")) != 200:
                continue
            sel = _f(r.get("selectivity_pct"))
            sp = _f(r.get("speedup"))
            if sel is not None and sp is not None:
                by_sel[round(sel)] = sp
        return [by_sel.get(s) for s in sels]

    for vals, label in [(jac_speedup(JAC_NAIVE_ROOT), LABEL_NAIVE),
                        (jac_speedup(JAC_FP_ROOT),    LABEL_FP)]:
        cleaned = [(s, v) for s, v in zip(sels, vals) if v is not None]
        if not cleaned:
            continue
        xs = [c[0] for c in cleaned]
        ys = [c[1] for c in cleaned]
        ax2.plot(xs, ys, marker=MARKERS[label], color=COLORS[label],
                 linewidth=2.5, markersize=10, label=label)
        for xv, yv in cleaned:
            ax2.annotate(f"{yv:.0f}×", (xv, yv), textcoords="offset points",
                         xytext=(0, 8), ha="center", fontsize=8, fontweight="bold")

    ax2.set_xlabel("Selectivity (%)")
    ax2.set_ylabel("Speedup (index ON vs OFF)")
    ax2.set_title("Topology-Index Speedup vs Selectivity")
    ax2.invert_xaxis()
    ax2.legend(fontsize=9)
    ax2.grid(True, alpha=0.3)

    plt.suptitle("Chart 1 — Core Topology Index: Selectivity Sweep")
    plt.tight_layout()
    save(fig, "1_selectivity_sweep.png")


# ---------------------------------------------------------------------------
# Chart 2 — Fan-out sweep (~5% selectivity)
# ---------------------------------------------------------------------------

def chart_fanout():
    print("[2] fan-out sweep")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6))

    sel_5 = lambda s: s is not None and 4 <= s <= 6
    fans = [50, 100, 200, 400, 500]

    def jac_at_fan(root):
        pts = jac_eval_points(root, sel_filter=sel_5)
        by_fan = {int(f): v for _, f, v in pts}
        return [by_fan.get(f) for f in fans]

    def neo_at_fan():
        pts = neo_eval_points(sel_filter=sel_5)
        by_fan = {int(f): v for _, f, v in pts}
        return [by_fan.get(f) for f in fans]

    naive = jac_at_fan(JAC_NAIVE_ROOT)
    fp    = jac_at_fan(JAC_FP_ROOT)
    neo   = neo_at_fan()

    sql_by = dict(sql_eval_fanout())
    ht_by  = dict(ht_eval_fanout())
    sql = [sql_by.get(f) for f in fans]
    ht  = [ht_by.get(f)  for f in fans]

    for vals, label in [(naive, LABEL_NAIVE), (fp, LABEL_FP),
                        (sql, LABEL_SQL), (ht, LABEL_HT), (neo, LABEL_NEO)]:
        cleaned = [(f, v) for f, v in zip(fans, vals) if v is not None]
        if not cleaned:
            continue
        ax1.plot([c[0] for c in cleaned], [c[1] for c in cleaned],
                 marker=MARKERS[label], color=COLORS[label],
                 linewidth=2.5, markersize=9, label=label)

    ax1.set_xlabel("Fan-out (total outgoing edges per node)")
    ax1.set_ylabel("Median load_feed latency (ms)")
    ax1.set_title("Latency vs Fan-out (~5% selectivity)")
    ax1.set_yscale("log")
    ax1.legend(fontsize=9, loc="upper left")
    ax1.grid(True, alpha=0.3, which="both")

    # Speedup panel — Jac ON vs OFF
    def jac_sp_at_fan(root):
        rows = jac_eval_rows(root)
        by_fan = {}
        for r in rows:
            sel = _f(r.get("selectivity_pct"))
            if not (sel is not None and 4 <= sel <= 6):
                continue
            f = _f(r.get("fan_out"))
            sp = _f(r.get("speedup"))
            if f is not None and sp is not None:
                by_fan[int(f)] = sp
        return [by_fan.get(f) for f in fans]

    for root, label in [(JAC_NAIVE_ROOT, LABEL_NAIVE), (JAC_FP_ROOT, LABEL_FP)]:
        vals = jac_sp_at_fan(root)
        cleaned = [(f, v) for f, v in zip(fans, vals) if v is not None]
        if not cleaned:
            continue
        ax2.plot([c[0] for c in cleaned], [c[1] for c in cleaned],
                 marker=MARKERS[label], color=COLORS[label],
                 linewidth=2.5, markersize=10, label=label)
        for fv, yv in cleaned:
            ax2.annotate(f"{yv:.0f}×", (fv, yv), textcoords="offset points",
                         xytext=(0, 8), ha="center", fontsize=8, fontweight="bold")

    ax2.set_xlabel("Fan-out (total edges)")
    ax2.set_ylabel("Speedup (index ON vs OFF)")
    ax2.set_title("Topology-Index Speedup vs Fan-out")
    ax2.legend(fontsize=9)
    ax2.grid(True, alpha=0.3)

    plt.suptitle("Chart 2 — Core Topology Index: Fan-out Sweep")
    plt.tight_layout()
    save(fig, "2_fanout_sweep.png")


# ---------------------------------------------------------------------------
# Chart 3 — Archetype sweep
# ---------------------------------------------------------------------------

def chart_archetypes():
    print("[3] archetype sweep")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

    archetypes = ["Lurker", "Celebrity", "Power User", "Bot/Spammer", "Channel Admin"]
    labels = ["Lurker\n(0.1x)", "Celebrity\n(0.5x)", "Power User\n(0.5x)",
              "Bot/Spammer\n(0.5x)", "Channel Admin\n(0.5x)"]

    def jac_arch(root, scale=0.5):
        rows = _read_csv(jac_path(root, "archetype_results")) or []
        out = {}
        for r in rows:
            if _f(r.get("scale")) != scale:
                continue
            v = _first(r, "on_median_ms")
            out[r.get("archetype")] = v
        return out

    def fix_lurker(root, d):
        rows = _read_csv(jac_path(root, "archetype_results")) or []
        for r in rows:
            if r.get("archetype") == "Lurker" and _f(r.get("scale")) == 0.1:
                v = _first(r, "on_median_ms")
                if v is not None:
                    d["Lurker"] = v
                break
        return d

    def other_arch(rows):
        if not rows:
            return {a: None for a in archetypes}
        out = {}
        for r in rows:
            if _f(r.get("scale")) != 0.5:
                continue
            out[r.get("archetype")] = _first(r, "median_ms")
        return out

    naive = fix_lurker(JAC_NAIVE_ROOT, jac_arch(JAC_NAIVE_ROOT))
    fp    = fix_lurker(JAC_FP_ROOT,    jac_arch(JAC_FP_ROOT))
    sql   = other_arch(_read_csv(sql_path("archetypes")))
    ht    = other_arch(_read_csv(ht_path("archetypes")))
    neo   = other_arch(_read_csv(neo_path("archetypes")))

    x = np.arange(len(archetypes))
    n_bars = 5
    w = 0.16

    def plot_bars(idx, data, label):
        offset = (idx - n_bars / 2 + 0.5) * w
        cleaned = [(i, data.get(a)) for i, a in enumerate(archetypes)
                   if data.get(a) is not None]
        if not cleaned:
            return
        xs = [i + offset for i, _ in cleaned]
        ys = [v for _, v in cleaned]
        ax1.bar(xs, ys, w, label=label, color=COLORS[label],
                edgecolor="white", linewidth=0.4)

    plot_bars(0, naive, LABEL_NAIVE)
    plot_bars(1, fp,    LABEL_FP)
    plot_bars(2, sql,   LABEL_SQL)
    plot_bars(3, ht,    LABEL_HT)
    plot_bars(4, neo,   LABEL_NEO)

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9)
    ax1.set_ylabel("Median load_feed latency (ms)")
    ax1.set_title("Latency by User Archetype")
    ax1.set_yscale("log")
    ax1.legend(fontsize=8, loc="upper right", ncol=2)
    ax1.grid(True, alpha=0.3, axis="y", which="both")

    # Speedup panel — Jac OFF/ON
    def jac_sp(root, scale=0.5):
        rows = _read_csv(jac_path(root, "archetype_results")) or []
        out = {}
        for r in rows:
            target = 0.1 if r.get("archetype") == "Lurker" else scale
            if _f(r.get("scale")) != target:
                continue
            out[r.get("archetype")] = _first(r, "speedup")
        return out

    naive_sp = jac_sp(JAC_NAIVE_ROOT)
    fp_sp    = jac_sp(JAC_FP_ROOT)

    n_bars2 = 2
    w2 = 0.36
    for idx, (data, label) in enumerate([(naive_sp, LABEL_NAIVE), (fp_sp, LABEL_FP)]):
        offset = (idx - n_bars2 / 2 + 0.5) * w2
        cleaned = [(i, data.get(a)) for i, a in enumerate(archetypes)
                   if data.get(a) is not None]
        if not cleaned:
            continue
        xs = [i + offset for i, _ in cleaned]
        ys = [v for _, v in cleaned]
        bars = ax2.bar(xs, ys, w2, label=label, color=COLORS[label],
                       edgecolor="white", linewidth=0.4)
        _annotate_bars(ax2, bars, fmt="{:.0f}×", fontsize=8)

    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=9)
    ax2.set_ylabel("Speedup (index ON vs OFF)")
    ax2.set_title("Topology-Index Speedup by Archetype")
    ax2.legend(fontsize=9)
    ax2.grid(True, alpha=0.3, axis="y")

    plt.suptitle("Chart 3 — User Archetype Sweep")
    plt.tight_layout()
    save(fig, "3_archetype_sweep.png")


# ---------------------------------------------------------------------------
# Chart 4 — Write/read latency + visibility
# ---------------------------------------------------------------------------

def chart_write_read():
    print("[4] write-then-read")
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(19, 6))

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
            wm = _first(r, "write_median_ms")
            rm = _first(r, "read_median_ms")
            vis = _first(r, "visibility_pct")
            if wm is None or rm is None:
                continue
            label = r.get("scenario", "")
            if prefer_warm and "(cold)" in label and sc in out:
                continue
            if sc not in out or (prefer_warm and "(warm)" in label):
                out[sc] = (wm, rm, vis)
        return out

    naive = extract(_read_csv(jac_path(JAC_NAIVE_ROOT, "write_read_results")), prefer_warm=True)
    fp    = extract(_read_csv(jac_path(JAC_FP_ROOT,    "write_read_results")), prefer_warm=True)
    sql   = extract(_read_csv(sql_path("write_read")))
    ht    = extract(_read_csv(ht_path("write_read")))
    neo   = extract(_read_csv(neo_path("write_read")))

    keys = ["S1", "S2", "S3"]
    titles = ["S1: Self\nwrite-read", "S2: Cross-user\nwrite-read", "S3: Follow\nthen-read"]

    n_bars = 5
    w = 0.16
    x = np.arange(len(keys))

    def plot_grouped(ax, idx_metric, ylabel, title):
        for offset_idx, label in enumerate(ORDER):
            data = {LABEL_NAIVE: naive, LABEL_FP: fp,
                    LABEL_SQL: sql, LABEL_HT: ht, LABEL_NEO: neo}[label]
            offset = (offset_idx - n_bars / 2 + 0.5) * w
            vals = [data.get(k, (None, None, None))[idx_metric] for k in keys]
            cleaned = [(i, v) for i, v in enumerate(vals) if v is not None]
            if not cleaned:
                continue
            xs = [i + offset for i, _ in cleaned]
            ys = [v for _, v in cleaned]
            ax.bar(xs, ys, w, label=label, color=COLORS[label],
                   edgecolor="white", linewidth=0.4)
        ax.set_xticks(x)
        ax.set_xticklabels(titles, fontsize=9)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.set_yscale("log")
        ax.grid(True, alpha=0.3, axis="y", which="both")
        ax.legend(fontsize=7, loc="upper right")

    plot_grouped(ax1, 0, "Write latency (ms)", "Write Latency")
    plot_grouped(ax2, 1, "Read latency (ms)",  "Read Latency")

    # Visibility panel
    s3_data, s3_labels, s3_colors = [], [], []
    for label, data in [(LABEL_NAIVE, naive), (LABEL_FP, fp),
                        (LABEL_SQL, sql), (LABEL_HT, ht), (LABEL_NEO, neo)]:
        v = data.get("S3", (None, None, None))[2]
        if v is not None:
            s3_labels.append(label.replace(" + ", "\n+ "))
            s3_data.append(v)
            s3_colors.append(COLORS[label])
    bars = ax3.bar(s3_labels, s3_data, color=s3_colors, edgecolor="white", linewidth=0.5)
    ax3.set_ylabel("Visibility (%)")
    ax3.set_title("S3 Follow-Then-Read Visibility")
    ax3.set_ylim(0, 120)
    ax3.grid(True, alpha=0.3, axis="y")
    ax3.tick_params(axis="x", labelsize=8)
    for b, v in zip(bars, s3_data):
        ax3.text(b.get_x() + b.get_width() / 2, v + 3, f"{v:.0f}%",
                 ha="center", fontsize=10, fontweight="bold")

    plt.suptitle("Chart 4 — Write-Then-Read Latency & Visibility")
    plt.tight_layout()
    save(fig, "4_write_read.png")


# ---------------------------------------------------------------------------
# Chart 5 — get_profile (cross-backend, vs follower count)
# ---------------------------------------------------------------------------

def chart_get_profile():
    print("[5] get_profile")
    fig, ax = plt.subplots(figsize=(11, 6.5))

    def get_op_series(rows, op_name, value_keys=("warm_median_ms", "median_ms", "cold_median_ms")):
        if not rows:
            return {}
        out = {}
        for r in rows:
            if op_name not in (r.get("operation") or ""):
                continue
            n = _f(r.get("n"))
            v = _first(r, *value_keys)
            if n is not None and v is not None:
                out[int(n)] = v
        return out

    naive = get_op_series(_read_csv(jac_path(JAC_NAIVE_ROOT, "graph_ops_results")), "get_profile",
                          value_keys=("cold_median_ms", "median_ms"))
    fp    = get_op_series(_read_csv(jac_path(JAC_FP_ROOT,    "graph_ops_results")), "get_profile",
                          value_keys=("cold_median_ms", "median_ms"))
    sql   = get_op_series(_read_csv(sql_path("graph_ops")), "get_profile")
    ht    = get_op_series(_read_csv(ht_path("graph_ops")),  "get_profile")
    neo   = get_op_series(_read_csv(neo_path("graph_ops")), "get_profile")

    followers = sorted(set().union(*(d.keys() for d in (naive, fp, sql, ht, neo) if d)))
    if not followers:
        followers = [50, 200, 500]

    for data, label in [(naive, LABEL_NAIVE), (fp, LABEL_FP),
                        (sql, LABEL_SQL), (ht, LABEL_HT), (neo, LABEL_NEO)]:
        xs = [f for f in followers if f in data]
        ys = [data[f] for f in xs]
        if xs:
            ax.plot(xs, ys, marker=MARKERS[label], color=COLORS[label],
                    linewidth=2.5, markersize=10, label=label)

    ax.set_xlabel("Number of followers")
    ax.set_ylabel("Median latency (ms)")
    ax.set_title("get_profile latency vs follower count (cold)")
    ax.set_yscale("log")
    ax.legend(fontsize=10, loc="center left", bbox_to_anchor=(1.02, 0.5),
              frameon=True, borderaxespad=0)
    ax.grid(True, alpha=0.3, which="both")

    plt.suptitle("Chart 5 — Graph Op: get_profile")
    plt.tight_layout()
    save(fig, "5_get_profile.png")


# ---------------------------------------------------------------------------
# Chart 6 — delete_tweet (cross-backend, single op)
# ---------------------------------------------------------------------------

def chart_delete_tweet():
    print("[6] delete_tweet")
    fig, ax = plt.subplots(figsize=(11, 6.5))

    def del_value(rows, key="delete_tweet (regular)"):
        if not rows:
            return None
        for r in rows:
            op = r.get("operation") or ""
            if key == op or (key.startswith("delete_tweet") and op == "delete_tweet"):
                return _first(r, "cold_median_ms", "median_ms", "warm_median_ms")
        return None

    bars_data = {}
    for label, root in [(LABEL_NAIVE, JAC_NAIVE_ROOT), (LABEL_FP, JAC_FP_ROOT)]:
        v = del_value(_read_csv(jac_path(root, "graph_ops_results")), "delete_tweet (regular)")
        if v is not None:
            bars_data[label] = v
    for label, p in [(LABEL_SQL, sql_path("graph_ops")),
                     (LABEL_HT,  ht_path("graph_ops")),
                     (LABEL_NEO, neo_path("graph_ops"))]:
        v = del_value(_read_csv(p), "delete_tweet")
        if v is not None:
            bars_data[label] = v

    labels_order = [l for l in ORDER if l in bars_data]
    ys = [bars_data[l] for l in labels_order]
    xs_labels = [l.replace(" + ", "\n+ ") for l in labels_order]
    bars = ax.bar(xs_labels, ys, color=[COLORS[l] for l in labels_order],
                  edgecolor="white", linewidth=0.5)
    _annotate_bars(ax, bars, fmt="{:.1f} ms", fontsize=10)

    ax.set_ylabel("Median latency (ms)")
    ax.set_title("delete_tweet latency (50 owned tweets)")
    ax.set_yscale("log")
    ax.grid(True, alpha=0.3, axis="y", which="both")
    ax.tick_params(axis="x", labelsize=9)

    plt.suptitle("Chart 6 — Graph Op: delete_tweet")
    plt.tight_layout()
    save(fig, "6_delete_tweet.png")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print(f"Generating selected charts -> {os.path.relpath(OUTPUT_DIR, HERE)}/")
    chart_selectivity()
    chart_fanout()
    chart_archetypes()
    chart_write_read()
    chart_get_profile()
    chart_delete_tweet()
    print("Done.")


if __name__ == "__main__":
    main()
