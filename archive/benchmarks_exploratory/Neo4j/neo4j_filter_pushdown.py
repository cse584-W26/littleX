"""Filter pushdown baseline for Neo4j — direct port of bench_filter_pushdown.py.

Mirrors littleX-benchmarks/bench_filter_pushdown.py and
littleX_sqlalchemy_jac/benchmarks/bench_filter_pushdown.py one-to-one,
running the SAME three needle-in-a-haystack scenarios:

  1. follow_user at scale  — global Profile lookup by jac_id
  2. like_tweet at scale   — global Tweet lookup by jac_id
  3. delete_tweet at scale — targeted (Profile -> Tweet) delete by jac_id

This is a SINGLE-CURVE database baseline. Neo4j is not run with an artificial
"OFF" mode; it executes the workload in its natural, indexed configuration —
the same way a Neo4j developer would write these queries by hand. The result
is the graph-DB floor against which Jac OFF / Jac ON / SQLAlchemy can be
plotted on shared axes.

CSV columns are intentionally identical to the SQLAlchemy/Jac benches so the
combined chart generator can stitch them together with no munging:
    operation, scale, n, median_ms, mean_ms, min_ms, max_ms

Usage:
    python neo4j_filter_pushdown.py -r 10
    python neo4j_filter_pushdown.py -r 10 --user-counts 50,200,500 --tweet-counts 50,200,500
"""

import argparse
import csv
import os
import statistics
import time

import neo4j_littlex_schema as schema


parser = argparse.ArgumentParser(description="Neo4j filter-pushdown baseline (single curve)")
parser.add_argument("-u", "--uri", default=schema.DEFAULT_URI)
parser.add_argument("--user", default=schema.DEFAULT_USER)
parser.add_argument("--password", default=schema.DEFAULT_PASSWORD)
parser.add_argument("-r", "--runs", default=10, type=int,
                    help="Timed runs per scenario per scale")
parser.add_argument("--user-counts", default="50,200,500",
                    help="Comma-separated user counts to sweep")
parser.add_argument("--tweet-counts", default="50,200,500",
                    help="Comma-separated tweet counts (delete scenario)")
parser.add_argument("--output", default="neo4j_filter_pushdown_results")
args = parser.parse_args()

os.makedirs(args.output, exist_ok=True)

USER_COUNTS = [int(x) for x in args.user_counts.split(",")]
TWEET_COUNTS = [int(x) for x in args.tweet_counts.split(",")]


def measure_ms(fn):
    """Time a single call. Returns (latency_ms, return_value)."""
    t0 = time.perf_counter()
    result = fn()
    return (time.perf_counter() - t0) * 1000, result


def stats_row(operation, scale_label, n, times):
    return {
        "operation": operation,
        "scale": scale_label,
        "n": n,
        "median_ms": round(statistics.median(times), 1),
        "mean_ms": round(statistics.mean(times), 1),
        "min_ms": round(min(times), 1),
        "max_ms": round(max(times), 1),
    }


# ---------------------------------------------------------------------------
# Scenario 1: follow_user at scale
# Jac:        [allroots()-->(?:Profile, jac_id == X)] then create Follow edge
# Neo4j:      MATCH (target:Profile {jac_id: $tid}) MERGE (me)-[:FOLLOW]->target
# ---------------------------------------------------------------------------

def bench_follow_user(session):
    print("=" * 60)
    print("1. FOLLOW_USER — global Profile lookup by jac_id")
    print("   Cypher: MATCH (:Profile {jac_id:$tid}) MERGE (me)-[:FOLLOW]->target")
    print("=" * 60)

    rows = []
    for n_users in USER_COUNTS:
        print(f"\n  Creating {n_users} users ...")
        # Sterile slate per scale so prior data doesn't pollute results.
        schema.reset_database(session)

        target_ids = []
        for i in range(n_users):
            uid = schema.create_user(session, f"FP_F_{n_users}_{i}")
            target_ids.append(uid)
            if (i + 1) % 100 == 0:
                print(f"    {i + 1}/{n_users}")

        bench_uid = schema.create_user(session, f"FPBenchFollow_{n_users}")

        # Warm up — first call pays planner cache cost; we don't measure it.
        schema.follow_user(session, bench_uid, target_ids[0])

        times = []
        for i in range(min(args.runs, len(target_ids) - 1)):
            target = target_ids[i + 1]
            ms, _ = measure_ms(lambda: schema.follow_user(session, bench_uid, target))
            times.append(ms)

        med = statistics.median(times)
        print(f"  follow_user ({n_users} users): med={med:.1f}ms  "
              f"mean={statistics.mean(times):.1f}ms")
        rows.append(stats_row("follow_user", f"{n_users} users", n_users, times))

    return rows


# ---------------------------------------------------------------------------
# Scenario 2: like_tweet at scale
# Jac:        find_tweet -> [allroots()-->(?:Profile)-->(?:Tweet, jac_id == X)]
# Neo4j:      MATCH (t:Tweet {jac_id: $tid}) ... toggle me.username in t.likes
# ---------------------------------------------------------------------------

def bench_like_tweet(session):
    print("\n" + "=" * 60)
    print("2. LIKE_TWEET — global Tweet lookup by jac_id")
    print("   Cypher: MATCH (:Tweet {jac_id:$tid}) SET t.likes = ...")
    print("=" * 60)

    rows = []
    for n_users in USER_COUNTS:
        print(f"\n  Setting up {n_users} users with 5 tweets each ...")
        schema.reset_database(session)

        tweet_ids_all = []
        for i in range(n_users):
            uid = schema.create_user(session, f"FP_L_{n_users}_{i}")
            for t in range(5):
                tid = schema.create_tweet(session, uid, f"Like test {n_users}_{i}_{t}")
                tweet_ids_all.append(tid)
            if (i + 1) % 100 == 0:
                print(f"    {i + 1}/{n_users}")

        total_tweets = len(tweet_ids_all)
        print(f"  {total_tweets} tweets across {n_users} users.")

        liker_uid = schema.create_user(session, f"FPLiker_{n_users}")

        # Warm up
        schema.like_tweet(session, liker_uid, tweet_ids_all[0])

        times = []
        for i in range(min(args.runs, len(tweet_ids_all) - 1)):
            tid = tweet_ids_all[i + 1]
            ms, _ = measure_ms(lambda: schema.like_tweet(session, liker_uid, tid))
            times.append(ms)

        med = statistics.median(times)
        print(f"  like_tweet ({n_users} users, {total_tweets} tweets): "
              f"med={med:.1f}ms  mean={statistics.mean(times):.1f}ms")
        rows.append(stats_row(
            "like_tweet",
            f"{n_users} users ({total_tweets} tweets)",
            total_tweets,
            times,
        ))

    return rows


# ---------------------------------------------------------------------------
# Scenario 3: delete_tweet at scale
# Jac:        [profile-->(?:Tweet, jac_id == X)] then del
# Neo4j:      MATCH (me)-[:POST]->(t:Tweet {jac_id:$tid}) DETACH DELETE t
# ---------------------------------------------------------------------------

def bench_delete_tweet(session):
    print("\n" + "=" * 60)
    print("3. DELETE_TWEET — owned Tweet lookup + delete by jac_id")
    print("   Cypher: MATCH (me)-[:POST]->(:Tweet {jac_id:$tid}) DETACH DELETE")
    print("=" * 60)

    rows = []
    for n_tweets in TWEET_COUNTS:
        print(f"\n  Creating user with {n_tweets} tweets ...")
        schema.reset_database(session)

        owner = schema.create_user(session, f"FPDel_{n_tweets}")
        tweet_ids = []
        for i in range(n_tweets):
            tid = schema.create_tweet(session, owner, f"Delete test {n_tweets}_{i}")
            tweet_ids.append(tid)
            if (i + 1) % 100 == 0:
                print(f"    {i + 1}/{n_tweets}")

        times = []
        for i in range(min(args.runs, len(tweet_ids))):
            tid = tweet_ids[i]
            ms, _ = measure_ms(lambda: schema.delete_tweet(session, owner, tid))
            times.append(ms)

        med = statistics.median(times)
        print(f"  delete_tweet ({n_tweets} tweets): med={med:.1f}ms  "
              f"mean={statistics.mean(times):.1f}ms")
        rows.append(stats_row("delete_tweet", f"{n_tweets} tweets", n_tweets, times))

    return rows


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def write_csv(all_rows):
    csv_path = os.path.join(args.output, "results.csv")
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=all_rows[0].keys())
        writer.writeheader()
        writer.writerows(all_rows)
    print(f"\nCSV saved to {csv_path}")


def write_chart(follow_rows, like_rows, delete_rows):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not available; skipping chart.")
        return

    fig, axes = plt.subplots(1, 3, figsize=(18, 5))
    for ax, data, title in [
        (axes[0], follow_rows, "follow_user\n(global Profile lookup by jac_id)"),
        (axes[1], like_rows,   "like_tweet\n(global Tweet lookup by jac_id)"),
        (axes[2], delete_rows, "delete_tweet\n(owned Tweet delete by jac_id)"),
    ]:
        x = [r["n"] for r in data]
        y = [r["median_ms"] for r in data]
        ax.plot(x, y, "o-", color="#9333ea", linewidth=2, markersize=8, label="Neo4j")
        ax.set_xlabel("Scale (items)")
        ax.set_ylabel("Median Latency (ms)")
        ax.set_title(title)
        ax.grid(True, alpha=0.3)
        ax.legend()
        for xi, yi in zip(x, y):
            ax.annotate(f"{yi:.1f}ms", (xi, yi), textcoords="offset points",
                        xytext=(0, 10), ha="center", fontsize=9)

    plt.tight_layout()
    chart_path = os.path.join(args.output, "neo4j_filter_pushdown.png")
    plt.savefig(chart_path, dpi=150)
    plt.close()
    print(f"Chart saved to {chart_path}")


def main():
    print(f"Connecting to Neo4j at {args.uri}")
    print(f"Output directory: {args.output}/\n")

    driver = schema.connect(args.uri, args.user, args.password)
    try:
        with driver.session() as session:
            follow_rows = bench_follow_user(session)
            like_rows = bench_like_tweet(session)
            delete_rows = bench_delete_tweet(session)
    finally:
        driver.close()

    all_rows = follow_rows + like_rows + delete_rows
    write_csv(all_rows)
    write_chart(follow_rows, like_rows, delete_rows)


if __name__ == "__main__":
    main()
