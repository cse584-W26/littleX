"""Write-then-read latency / visibility benchmark for Neo4j (database baseline).

One-to-one port of bench_write_read.py from the SQLAlchemy and Jac suites.

Three scenarios, all measuring how quickly a newly written tweet appears in
a subsequent feed read:

  S1 — Self write-read:        writer posts, writer reads, checks visibility
  S2 — Cross-user write-read:  writer posts, follower reads, checks visibility
  S3 — Follow-then-read:       reader follows new target, reads, counts deltas

For Neo4j these are all single transactions inside one bolt session, so
visibility should always be 100% (read-your-own-writes is a baseline graph-DB
guarantee). The point of running this on Neo4j is to give the reader a
visual reference for how a strongly-consistent backend behaves on the same
workload that jac-scale runs against MongoDB.

CSV columns are byte-compatible:
    scenario, write_median_ms, read_median_ms, visibility_pct

Usage:
    python neo4j_write_read.py -r 10
"""

import argparse
import csv
import os
import statistics
import time

import neo4j_littlex_schema as schema


parser = argparse.ArgumentParser(description="Write-then-read latency (Neo4j)")
parser.add_argument("-u", "--uri", default=schema.DEFAULT_URI)
parser.add_argument("--user", default=schema.DEFAULT_USER)
parser.add_argument("--password", default=schema.DEFAULT_PASSWORD)
parser.add_argument("-r", "--runs", default=10, type=int)
parser.add_argument("--output", default="neo4j_write_read_results")
args = parser.parse_args()

os.makedirs(args.output, exist_ok=True)


def measure_ms(fn):
    t0 = time.perf_counter()
    result = fn()
    return (time.perf_counter() - t0) * 1000, result


def main():
    print(f"Connecting to Neo4j at {args.uri}")
    driver = schema.connect(args.uri, args.user, args.password)
    csv_data = []

    try:
        with driver.session() as session:
            schema.reset_database(session)

            print("Setting up users ...")
            writer_uid = schema.create_user(session, "WriterUser")
            for i in range(5):
                schema.create_tweet(session, writer_uid, f"Initial tweet {i}")

            reader_uid = schema.create_user(session, "ReaderUser")
            schema.follow_user(session, reader_uid, writer_uid)

            unfollowed_uid = schema.create_user(session, "UnfollowedUser")
            for i in range(10):
                schema.create_tweet(session, unfollowed_uid, f"Unfollowed tweet {i}")

            print("Setup complete.\n")

            # ----- S1: Self write-read -----
            print(f"=== S1: Self write-then-read ({args.runs} runs) ===")
            s1_write, s1_read, s1_found = [], [], []
            for i in range(args.runs):
                schema.load_feed(session, writer_uid)  # warm

                marker = f"S1 tweet {i}"
                w_ms, _ = measure_ms(
                    lambda: schema.create_tweet(
                        session, writer_uid, f"{marker} {time.time():.0f}"
                    )
                )
                r_ms, feed = measure_ms(lambda: schema.load_feed(session, writer_uid))
                found = any(marker in t["content"] for t in feed)
                s1_write.append(w_ms)
                s1_read.append(r_ms)
                s1_found.append(found)
                print(f"  Run {i + 1}: write={w_ms:.1f}ms  read={r_ms:.1f}ms  found={found}")

            # ----- S2: Cross-user write-read -----
            print(f"\n=== S2: Cross-user write-then-read ({args.runs} runs) ===")
            s2_write, s2_read, s2_found = [], [], []
            for i in range(args.runs):
                schema.load_feed(session, writer_uid)
                schema.load_feed(session, reader_uid)

                marker = f"S2 tweet {i}"
                w_ms, _ = measure_ms(
                    lambda: schema.create_tweet(
                        session, writer_uid, f"{marker} {time.time():.0f}"
                    )
                )
                r_ms, feed = measure_ms(lambda: schema.load_feed(session, reader_uid))
                found = any(marker in t["content"] for t in feed)
                s2_write.append(w_ms)
                s2_read.append(r_ms)
                s2_found.append(found)
                print(f"  Run {i + 1}: write={w_ms:.1f}ms  read={r_ms:.1f}ms  found={found}")

            # ----- S3: Follow-then-read -----
            print(f"\n=== S3: Follow-then-read ({args.runs} runs) ===")
            s3_follow, s3_read, s3_new = [], [], []
            follow_targets = []
            for i in range(args.runs):
                ft_uid = schema.create_user(session, f"FT_{i}")
                for t in range(3):
                    schema.create_tweet(session, ft_uid, f"FT {i} tweet {t}")
                follow_targets.append(ft_uid)

            for i in range(args.runs):
                feed_before = schema.load_feed(session, reader_uid)
                count_before = len(feed_before)
                f_ms, _ = measure_ms(
                    lambda: schema.follow_user(session, reader_uid, follow_targets[i])
                )
                r_ms, feed_after = measure_ms(
                    lambda: schema.load_feed(session, reader_uid)
                )
                count_after = len(feed_after)
                s3_follow.append(f_ms)
                s3_read.append(r_ms)
                s3_new.append(count_after - count_before)
                print(f"  Run {i + 1}: follow={f_ms:.1f}ms  read={r_ms:.1f}ms  "
                      f"+{count_after - count_before} tweets")
    finally:
        driver.close()

    print("\n" + "=" * 60)
    print("RESULTS")
    print("=" * 60)

    def fmt(times):
        return (f"mean={statistics.mean(times):.1f}ms  "
                f"med={statistics.median(times):.1f}ms  "
                f"min={min(times):.1f}ms")

    scenarios = [
        ("S1: Self write-read", s1_write, s1_read, s1_found),
        ("S2: Cross-user write-read", s2_write, s2_read, s2_found),
    ]
    for name, writes, reads, found in scenarios:
        vis = sum(found) / len(found) * 100
        print(f"\n{name}:")
        print(f"  Write: {fmt(writes)}")
        print(f"  Read:  {fmt(reads)}")
        print(f"  Visibility: {vis:.0f}%")

    print(f"\nS3: Follow-then-read:")
    print(f"  Follow: {fmt(s3_follow)}")
    print(f"  Read:   {fmt(s3_read)}")
    print(f"  Avg new tweets: {statistics.mean(s3_new):.1f}")

    for name, writes, reads, found in scenarios:
        csv_data.append({
            "scenario": name,
            "write_median_ms": round(statistics.median(writes), 1),
            "read_median_ms": round(statistics.median(reads), 1),
            "visibility_pct": round(sum(found) / len(found) * 100, 0),
        })
    csv_data.append({
        "scenario": "S3: Follow-then-read",
        "write_median_ms": round(statistics.median(s3_follow), 1),
        "read_median_ms": round(statistics.median(s3_read), 1),
        "visibility_pct": 100 if statistics.mean(s3_new) > 0 else 0,
    })

    csv_path = os.path.join(args.output, "results.csv")
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=csv_data[0].keys())
        writer.writeheader()
        writer.writerows(csv_data)
    print(f"\nCSV saved to {csv_path}")


if __name__ == "__main__":
    main()
