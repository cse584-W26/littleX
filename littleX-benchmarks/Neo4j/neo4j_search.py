"""Search query selectivity benchmark for Neo4j (database baseline).

One-to-one port of bench_search.py from the SQLAlchemy and Jac suites.

Creates N followed users, each posting M tweets sprinkled with hashtags
of varying frequency (#common ~50%, #moderate ~10%, #uncommon ~3%,
#rare ~0.5%), then runs load_feed_with_search() with 7 different query
filters and reports latency + result count for each.

The Neo4j-side filter is `WHERE toLower(t.content) CONTAINS toLower($q)`
pushed into Cypher (in neo4j_littlex_schema.load_feed_with_search), which
mirrors what a Neo4j developer would naturally write — Lucene full-text
indexes are NOT used here, by design, because the Jac/SQLAlchemy versions
also don't use a dedicated text index. Apples-to-apples.

CSV columns are byte-compatible:
    query, description, median_ms, mean_ms, avg_result_count, total_tweets

Usage:
    python neo4j_search.py -r 10 --tweets 500 --follows 50
"""

import argparse
import csv
import os
import statistics
import time

import neo4j_littlex_schema as schema


parser = argparse.ArgumentParser(description="Search query selectivity (Neo4j)")
parser.add_argument("-u", "--uri", default=schema.DEFAULT_URI)
parser.add_argument("--user", default=schema.DEFAULT_USER)
parser.add_argument("--password", default=schema.DEFAULT_PASSWORD)
parser.add_argument("-r", "--runs", default=10, type=int)
parser.add_argument("--tweets", default=500, type=int)
parser.add_argument("--follows", default=50, type=int)
parser.add_argument("--output", default="neo4j_search_results")
args = parser.parse_args()

os.makedirs(args.output, exist_ok=True)

# Same hashtag distribution as bench_search.py.
HASHTAGS = {"#common": 0.50, "#moderate": 0.10, "#uncommon": 0.03, "#rare": 0.005}

SEARCH_TERMS = [
    ("",            "No filter (baseline)"),
    ("tweet",       'Common ("tweet")'),
    ("#common",     "Common hashtag (~50%)"),
    ("#moderate",   "Moderate hashtag (~10%)"),
    ("#uncommon",   "Uncommon hashtag (~3%)"),
    ("#rare",       "Rare hashtag (~0.5%)"),
    ("#nonexistent", "Nonexistent (0 matches)"),
]


def main():
    print(f"Connecting to Neo4j at {args.uri}")
    print(f"Setting up: {args.follows} followed users, ~{args.tweets} total tweets\n")

    driver = schema.connect(args.uri, args.user, args.password)
    results = []

    try:
        with driver.session() as session:
            schema.reset_database(session)

            followee_ids = []
            tweets_per_user = max(1, args.tweets // args.follows)
            tweet_idx = 0

            for i in range(args.follows):
                uid = schema.create_user(session, f"SearchUser_{i}")
                followee_ids.append(uid)
                for _ in range(tweets_per_user):
                    content = f"Tweet number {tweet_idx} by user {i}"
                    # Mirror bench_search.py:42 — pseudo-random tag sprinkle
                    # using the same `(idx*7 + hash(tag)) % int(1/prob) == 0`
                    # rule so the resulting hashtag distribution is identical
                    # in shape to the SQLAlchemy/Jac runs.
                    for tag, prob in HASHTAGS.items():
                        if (tweet_idx * 7 + hash(tag)) % int(1 / prob) == 0:
                            content += f" {tag}"
                    schema.create_tweet(session, uid, content)
                    tweet_idx += 1
                if (i + 1) % 20 == 0:
                    print(f"  Created {i + 1}/{args.follows} users")

            total_tweets = tweet_idx
            bench_uid = schema.create_user(session, "SearchBencher")
            for uid in followee_ids:
                schema.follow_user(session, bench_uid, uid)
            for i in range(10):
                schema.create_tweet(session, bench_uid, f"My tweet {i} #common #moderate")

            print(f"Setup complete. {total_tweets} tweets.\n")

            for query, description in SEARCH_TERMS:
                print(f"--- {description} ---")
                # Warm up
                schema.load_feed_with_search(session, bench_uid, query)

                times = []
                counts = []
                for _ in range(args.runs):
                    t0 = time.perf_counter()
                    feed = schema.load_feed_with_search(session, bench_uid, query)
                    times.append((time.perf_counter() - t0) * 1000)
                    counts.append(len(feed))

                med = statistics.median(times)
                avg_count = statistics.mean(counts)
                print(f'  Query: "{query}"  Latency: med={med:.1f}ms  '
                      f"Results: {avg_count:.0f}\n")

                results.append({
                    "query": query if query else "(none)",
                    "description": description,
                    "median_ms": round(med, 1),
                    "mean_ms": round(statistics.mean(times), 1),
                    "avg_result_count": round(avg_count, 0),
                    "total_tweets": total_tweets,
                })
    finally:
        driver.close()

    csv_path = os.path.join(args.output, "results.csv")
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    print(f"CSV saved to {csv_path}")


if __name__ == "__main__":
    main()
