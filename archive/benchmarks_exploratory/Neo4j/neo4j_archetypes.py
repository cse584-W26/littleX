"""User archetype benchmark for Neo4j (database baseline).

One-to-one port of littleX_sqlalchemy_jac/benchmarks/bench_archetypes.py and
littleX-benchmarks/bench_archetypes.py.

Creates 5 different user shapes (Lurker / Celebrity / Power User / Bot /
Channel Admin) at varying scales and measures load_feed latency. The point
is to show that the Neo4j baseline behaves consistently across realistic
fan-out / selectivity profiles, so the corresponding Jac numbers can be
plotted on the same axes to defend the "abstraction is free" thesis.

CSV columns are byte-compatible with the SQLAlchemy/Jac versions:
    archetype, scale, follows, tweets, total_edges, selectivity_pct,
    median_ms, mean_ms, min_ms

Usage:
    python neo4j_archetypes.py -r 5 --scales 0.1,0.5
"""

import argparse
import csv
import os
import statistics
import time

import neo4j_littlex_schema as schema


parser = argparse.ArgumentParser(description="User archetype benchmark (Neo4j)")
parser.add_argument("-u", "--uri", default=schema.DEFAULT_URI)
parser.add_argument("--user", default=schema.DEFAULT_USER)
parser.add_argument("--password", default=schema.DEFAULT_PASSWORD)
parser.add_argument("-r", "--runs", default=5, type=int)
parser.add_argument("--output", default="neo4j_archetype_results")
parser.add_argument("--scales", default="0.1,0.5")
args = parser.parse_args()

os.makedirs(args.output, exist_ok=True)
SCALES = [float(x) for x in args.scales.split(",")]

# Identical to bench_archetypes.py — keep these in sync.
BASE_ARCHETYPES = [
    {"name": "Lurker",        "follows": 500,  "tweets": 0},
    {"name": "Celebrity",     "follows": 20,   "tweets": 500},
    {"name": "Power User",    "follows": 300,  "tweets": 200},
    {"name": "Bot/Spammer",   "follows": 1000, "tweets": 500},
    {"name": "Channel Admin", "follows": 50,   "tweets": 100},
]


def setup_archetype(session, idx, arch, follows, tweets):
    """Build one archetype: N followee profiles each with 3 tweets, then
    the main user with `tweets` tweets following all the followees.
    Returns the main user's jac_id.
    """
    followee_ids = []
    if follows > 0:
        print(f"    Creating {follows} followees ...")
        for i in range(follows):
            uid = schema.create_user(session, f"F{idx}_{i}")
            for t in range(3):
                schema.create_tweet(session, uid, f"F{idx}_{i} t{t}")
            followee_ids.append(uid)
            if (i + 1) % 100 == 0:
                print(f"      {i + 1}/{follows}")

    main_uid = schema.create_user(session, f'{arch["name"]}_{idx}')
    if tweets > 0:
        for i in range(tweets):
            schema.create_tweet(session, main_uid, f'{arch["name"]} tweet #{i}')

    if followee_ids:
        print(f"    Following {len(followee_ids)} users ...")
        for uid in followee_ids:
            schema.follow_user(session, main_uid, uid)

    return main_uid


def main():
    print(f"Connecting to Neo4j at {args.uri}")
    print(f"{len(BASE_ARCHETYPES)} archetypes x {len(SCALES)} scales, "
          f"{args.runs} runs each\n")

    driver = schema.connect(args.uri, args.user, args.password)
    results = []
    user_counter = 0

    try:
        with driver.session() as session:
            schema.reset_database(session)

            for arch in BASE_ARCHETYPES:
                for scale in SCALES:
                    follows = int(arch["follows"] * scale)
                    tweets = int(arch["tweets"] * scale)
                    total_edges = follows + tweets
                    selectivity = (tweets / total_edges * 100) if total_edges > 0 else 0

                    print(f'[{arch["name"]} @ {scale}x] follows={follows}, tweets={tweets}')
                    main_uid = setup_archetype(
                        session, user_counter, arch, follows, tweets
                    )
                    user_counter += 1

                    # Warm up — first call pays planner cost.
                    schema.load_feed(session, main_uid)

                    times = []
                    for _ in range(args.runs):
                        t0 = time.perf_counter()
                        schema.load_feed(session, main_uid)
                        times.append((time.perf_counter() - t0) * 1000)

                    med = statistics.median(times)
                    print(f"  Latency: med={med:.1f}ms  "
                          f"mean={statistics.mean(times):.1f}ms\n")

                    results.append({
                        "archetype": arch["name"],
                        "scale": scale,
                        "follows": follows,
                        "tweets": tweets,
                        "total_edges": total_edges,
                        "selectivity_pct": round(selectivity, 1),
                        "median_ms": round(med, 3),
                        "mean_ms": round(statistics.mean(times), 3),
                        "min_ms": round(min(times), 3),
                    })
    finally:
        driver.close()

    csv_path = os.path.join(args.output, "results.csv")
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    print(f"CSV saved to {csv_path}")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
    except ImportError:
        return

    archetype_names = list(dict.fromkeys(r["archetype"] for r in results))
    n_scales = len(SCALES)
    x = np.arange(len(archetype_names))
    width = 0.8 / n_scales

    fig, ax = plt.subplots(figsize=(12, 6))
    for i, scale in enumerate(SCALES):
        latencies = [r["median_ms"] for r in results if r["scale"] == scale]
        offset = (i - n_scales / 2 + 0.5) * width
        bars = ax.bar(x + offset, latencies, width, label=f"{scale}x scale")
        for bar, v in zip(bars, latencies):
            ax.text(bar.get_x() + bar.get_width() / 2, v + 1, f"{v:.0f}",
                    ha="center", fontsize=7)

    ax.set_xticks(x)
    ax.set_xticklabels(archetype_names, rotation=20, ha="right")
    ax.set_ylabel("Median Latency (ms)")
    ax.set_title("Neo4j load_feed Latency by Archetype and Scale")
    ax.legend()

    plt.tight_layout()
    chart_path = os.path.join(args.output, "archetype_benchmark.png")
    plt.savefig(chart_path, dpi=150)
    plt.close()
    print(f"Chart saved to {chart_path}")


if __name__ == "__main__":
    main()
