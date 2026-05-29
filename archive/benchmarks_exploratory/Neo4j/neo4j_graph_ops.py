"""Graph operations benchmark for Neo4j (database baseline).

One-to-one port of bench_graph_ops.py from the SQLAlchemy and Jac suites.

Two sub-benchmarks:
  1. get_profile with varying follower counts (50, 200, 500 default).
  2. delete_tweet of 50 owned tweets.

CSV columns are byte-compatible:
    operation, parameter, n, median_ms, mean_ms

Usage:
    python neo4j_graph_ops.py -r 5
"""

import argparse
import csv
import os
import statistics
import time

import neo4j_littlex_schema as schema


parser = argparse.ArgumentParser(description="Graph ops benchmark (Neo4j)")
parser.add_argument("-u", "--uri", default=schema.DEFAULT_URI)
parser.add_argument("--user", default=schema.DEFAULT_USER)
parser.add_argument("--password", default=schema.DEFAULT_PASSWORD)
parser.add_argument("-r", "--runs", default=5, type=int)
parser.add_argument("--output", default="neo4j_graph_ops_results")
parser.add_argument("--follower-counts", default="50,200,500")
args = parser.parse_args()

os.makedirs(args.output, exist_ok=True)
FOLLOWER_COUNTS = [int(x) for x in args.follower_counts.split(",")]


def measure_ms(fn):
    t0 = time.perf_counter()
    result = fn()
    return (time.perf_counter() - t0) * 1000, result


def main():
    print(f"Connecting to Neo4j at {args.uri}")
    driver = schema.connect(args.uri, args.user, args.password)
    results = []

    try:
        with driver.session() as session:
            schema.reset_database(session)

            # ============================================================
            # 1. get_profile — varying follower counts
            # ============================================================
            print("=" * 60)
            print("1. GET_PROFILE — varying follower counts")
            print("=" * 60)

            for n_followers in FOLLOWER_COUNTS:
                print(f"\n  Setting up celebrity with {n_followers} followers ...")
                celeb_uid = schema.create_user(session, f"Celebrity_{n_followers}")
                for i in range(20):
                    schema.create_tweet(session, celeb_uid, f"Celebrity tweet {i}")

                for i in range(n_followers):
                    fan_uid = schema.create_user(session, f"Fan_{n_followers}_{i}")
                    schema.follow_user(session, fan_uid, celeb_uid)
                    if (i + 1) % 100 == 0:
                        print(f"    {i + 1}/{n_followers} followers")

                # Warm up
                schema.get_profile(session, celeb_uid)

                times = []
                for _ in range(args.runs):
                    ms, _ = measure_ms(lambda: schema.get_profile(session, celeb_uid))
                    times.append(ms)

                med = statistics.median(times)
                print(f"  Results ({n_followers} followers): med={med:.1f}ms  "
                      f"mean={statistics.mean(times):.1f}ms")

                results.append({
                    "operation": "get_profile",
                    "parameter": f"{n_followers} followers",
                    "n": n_followers,
                    "median_ms": round(med, 1),
                    "mean_ms": round(statistics.mean(times), 1),
                })

            # ============================================================
            # 2. delete_tweet
            # ============================================================
            print("\n" + "=" * 60)
            print("2. DELETE_TWEET")
            print("=" * 60)

            del_uid = schema.create_user(session, "DeleteBencher")
            tweet_ids = []
            for t in range(50):
                tid = schema.create_tweet(session, del_uid, f"Delete tweet {t}")
                tweet_ids.append(tid)

            del_times = []
            for i in range(min(args.runs, len(tweet_ids))):
                ms, _ = measure_ms(
                    lambda: schema.delete_tweet(session, del_uid, tweet_ids[i])
                )
                del_times.append(ms)

            print(f"  delete_tweet: med={statistics.median(del_times):.1f}ms")

            results.append({
                "operation": "delete_tweet",
                "parameter": f"{len(tweet_ids)} tweets",
                "n": len(tweet_ids),
                "median_ms": round(statistics.median(del_times), 1),
                "mean_ms": round(statistics.mean(del_times), 1),
            })
    finally:
        driver.close()

    csv_path = os.path.join(args.output, "results.csv")
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    print(f"\nCSV saved to {csv_path}")


if __name__ == "__main__":
    main()
