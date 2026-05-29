"""Repeat-query / temporal locality benchmark for Neo4j (database baseline).

One-to-one port of bench_cache.py from the SQLAlchemy and Jac suites.

Neo4j has a server-side page cache (the equivalent of SQLAlchemy's connection
pool warmth and Jac's L1 anchor cache), so this script measures:

  1. First query (cold) vs N repeated queries (warm) — surfaces planner /
     page-cache warmup cost.
  2. Temporal locality after idle waits of 0/1/5/10 seconds.

CSV outputs are byte-compatible with the SQLAlchemy/Jac versions:
    repeat_query.csv:        scenario, median_ms, mean_ms
    temporal_locality.csv:   wait_seconds, median_ms, mean_ms, min_ms, max_ms

Usage:
    python neo4j_cache.py -r 5
"""

import argparse
import csv
import os
import statistics
import time

import neo4j_littlex_schema as schema


parser = argparse.ArgumentParser(description="Repeat-query / temporal locality (Neo4j)")
parser.add_argument("-u", "--uri", default=schema.DEFAULT_URI)
parser.add_argument("--user", default=schema.DEFAULT_USER)
parser.add_argument("--password", default=schema.DEFAULT_PASSWORD)
parser.add_argument("-r", "--runs", default=5, type=int)
parser.add_argument("--follows", default=40, type=int)
parser.add_argument("--wait-times", default="0,1,5,10")
parser.add_argument("--output", default="neo4j_cache_results")
args = parser.parse_args()

os.makedirs(args.output, exist_ok=True)
WAIT_TIMES = [int(x) for x in args.wait_times.split(",")]


def measure_ms(fn):
    t0 = time.perf_counter()
    result = fn()
    return (time.perf_counter() - t0) * 1000, result


def main():
    print(f"Connecting to Neo4j at {args.uri}")
    driver = schema.connect(args.uri, args.user, args.password)

    try:
        with driver.session() as session:
            schema.reset_database(session)

            print(f"Setting up {args.follows} followed users ...")
            followee_ids = []
            for i in range(args.follows):
                uid = schema.create_user(session, f"CacheUser_{i}")
                for t in range(3):
                    schema.create_tweet(session, uid, f"Cache user {i} tweet {t}")
                followee_ids.append(uid)
                if (i + 1) % 20 == 0:
                    print(f"  {i + 1}/{args.follows}")

            bench_uid = schema.create_user(session, "CacheBencher")
            for uid in followee_ids:
                schema.follow_user(session, bench_uid, uid)
            print("Setup complete.\n")

            # ----- Part 1: First query vs repeated -----
            print("=" * 60)
            print("1. FIRST QUERY vs REPEATED QUERIES")
            print("=" * 60)

            first_ms, _ = measure_ms(lambda: schema.load_feed(session, bench_uid))
            print(f"  First query: {first_ms:.1f}ms")

            repeat_times = []
            for _ in range(args.runs):
                ms, _ = measure_ms(lambda: schema.load_feed(session, bench_uid))
                repeat_times.append(ms)

            repeat_med = statistics.median(repeat_times)
            print(f"  Repeated: med={repeat_med:.1f}ms  "
                  f"mean={statistics.mean(repeat_times):.1f}ms")

            repeat_results = [
                {"scenario": "First query",
                 "median_ms": round(first_ms, 1),
                 "mean_ms": round(first_ms, 1)},
                {"scenario": "Repeated queries",
                 "median_ms": round(repeat_med, 1),
                 "mean_ms": round(statistics.mean(repeat_times), 1)},
            ]

            # ----- Part 2: Temporal locality -----
            print("\n" + "=" * 60)
            print("2. TEMPORAL LOCALITY")
            print("=" * 60)

            temporal_results = []
            for wait_sec in WAIT_TIMES:
                print(f"\n  Wait time: {wait_sec}s ...")
                times = []
                for _ in range(args.runs):
                    schema.load_feed(session, bench_uid)  # warm up
                    if wait_sec > 0:
                        time.sleep(wait_sec)
                    ms, _ = measure_ms(lambda: schema.load_feed(session, bench_uid))
                    times.append(ms)

                med = statistics.median(times)
                print(f"    Latency after {wait_sec}s: med={med:.1f}ms  "
                      f"mean={statistics.mean(times):.1f}ms")
                temporal_results.append({
                    "wait_seconds": wait_sec,
                    "median_ms": round(med, 1),
                    "mean_ms": round(statistics.mean(times), 1),
                    "min_ms": round(min(times), 1),
                    "max_ms": round(max(times), 1),
                })
    finally:
        driver.close()

    repeat_path = os.path.join(args.output, "repeat_query.csv")
    with open(repeat_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=repeat_results[0].keys())
        writer.writeheader()
        writer.writerows(repeat_results)
    print(f"\nCSV saved to {repeat_path}")

    temporal_path = os.path.join(args.output, "temporal_locality.csv")
    with open(temporal_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=temporal_results[0].keys())
        writer.writeheader()
        writer.writerows(temporal_results)
    print(f"CSV saved to {temporal_path}")


if __name__ == "__main__":
    main()
