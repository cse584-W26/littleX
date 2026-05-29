"""Search query selectivity benchmark.

Tests how content-based filtering (search_query in load_feed) interacts
with the topology index. Measures whether the two selectivity layers compose.

Scenarios:
  - No filter (baseline)
  - Common term ("tweet") — matches most content
  - Moderate term — matches ~10%
  - Rare hashtag — matches <1%
  - Nonexistent term — matches nothing

Usage:
    python bench_search.py -u http://localhost:8080 -r 10
"""

from core import parser, LittleXAPI
import json
import statistics
import csv
import os
import time

parser.description = 'Search query selectivity benchmark'
parser.add_argument('-r', '--runs', default=10, type=int,
                    help='Runs per search term (default: 10)')
parser.add_argument('--tweets', default=500, type=int,
                    help='Number of tweets to create (default: 500)')
parser.add_argument('--follows', default=50, type=int,
                    help='Number of users to follow (default: 50)')
parser.add_argument('--output', default='search_results',
                    help='Output directory')
args = parser.parse_args()

PASSWORD = 'testte'
os.makedirs(args.output, exist_ok=True)

api = LittleXAPI(args.url)

# Create content with known distribution
hashtags = {
    '#common': 0.50,     # 50% of tweets
    '#moderate': 0.10,   # 10%
    '#uncommon': 0.03,   # 3%
    '#rare': 0.005,      # 0.5%
}

print(f'Setting up: {args.follows} followed users, ~{args.tweets} total tweets')

# Create followed users with tweets
followee_ids = []
tweets_per_user = max(1, args.tweets // args.follows)
tweet_idx = 0

for i in range(args.follows):
    fapi = LittleXAPI(args.url)
    uid = fapi.create_user(f'search_user_{i}@bench.com', PASSWORD, f'SearchUser_{i}')
    followee_ids.append(uid)

    for t in range(tweets_per_user):
        content = f'Tweet number {tweet_idx} by user {i}'
        # Add hashtags based on distribution
        for tag, prob in hashtags.items():
            if (tweet_idx * 7 + hash(tag)) % int(1 / prob) == 0:
                content += f' {tag}'
        fapi.create_tweet(content)
        tweet_idx += 1

    if (i + 1) % 20 == 0:
        print(f'  Created {i+1}/{args.follows} users')

total_tweets = tweet_idx

# Create the benchmark user who follows everyone
bench_api = LittleXAPI(args.url)
bench_api.create_user('searchbench@bench.com', PASSWORD, 'SearchBencher')

for uid in followee_ids:
    bench_api.follow_user(uid)

# Also create some own tweets
for i in range(10):
    bench_api.create_tweet(f'My tweet {i} #common #moderate')

print(f'Setup complete. {total_tweets} total tweets across {args.follows} users.')
print()


def measure_search(query, runs):
    """Run load_feed with search_query and measure latency."""
    # Warm up
    bench_api.load_feed_with_search(query)

    times = []
    result_counts = []
    for i in range(runs):
        start = time.perf_counter()
        resp = bench_api.load_feed_with_search(query)
        elapsed = (time.perf_counter() - start) * 1000
        times.append(elapsed)

        feed = resp.json()['data']['reports'][0]
        result_counts.append(len(feed))

    return times, result_counts


# Search terms to test
search_terms = [
    ('', 'No filter (baseline)'),
    ('tweet', 'Common ("tweet" — matches all)'),
    ('#common', 'Common hashtag (~50%)'),
    ('#moderate', 'Moderate hashtag (~10%)'),
    ('#uncommon', 'Uncommon hashtag (~3%)'),
    ('#rare', 'Rare hashtag (~0.5%)'),
    ('#nonexistent', 'Nonexistent (0 matches)'),
]

results = []

for query, description in search_terms:
    print(f'--- {description} ---')
    times, counts = measure_search(query, args.runs)

    med_time = statistics.median(times)
    mean_count = statistics.mean(counts)

    print(f'  Query: "{query}"')
    print(f'  Latency: med={med_time:.1f}ms  mean={statistics.mean(times):.1f}ms  '
          f'min={min(times):.1f}ms  max={max(times):.1f}ms')
    print(f'  Results: {mean_count:.0f} tweets (of {total_tweets})')
    print()

    results.append({
        'query': query if query else '(none)',
        'description': description,
        'median_ms': round(med_time, 1),
        'mean_ms': round(statistics.mean(times), 1),
        'min_ms': round(min(times), 1),
        'max_ms': round(max(times), 1),
        'avg_result_count': round(mean_count, 0),
        'total_tweets': total_tweets,
        'selectivity_pct': round(mean_count / total_tweets * 100, 1) if total_tweets > 0 else 0,
    })

# Summary
print('=' * 60)
print('SUMMARY')
print('=' * 60)
baseline = results[0]['median_ms']
for r in results:
    overhead = ((r['median_ms'] - baseline) / baseline * 100) if baseline > 0 else 0
    print(f'  {r["description"]}: {r["median_ms"]:.1f}ms  '
          f'({r["avg_result_count"]:.0f} results, {overhead:+.1f}% vs baseline)')

# Write CSV
csv_path = os.path.join(args.output, 'results.csv')
with open(csv_path, 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=results[0].keys())
    writer.writeheader()
    writer.writerows(results)
print(f'\nCSV saved to {csv_path}')

# Generate charts
try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))

    labels = [r['description'].split('(')[0].strip() for r in results]
    latencies = [r['median_ms'] for r in results]
    counts = [r['avg_result_count'] for r in results]

    # Chart 1: Latency by search term
    x = np.arange(len(labels))
    colors = ['#3b82f6' if i == 0 else '#22c55e' for i in range(len(labels))]
    bars = ax1.bar(x, latencies, color=colors)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=30, ha='right', fontsize=8)
    ax1.set_ylabel('Median Latency (ms)')
    ax1.set_title('Feed Load Latency by Search Filter')
    for bar, v in zip(bars, latencies):
        ax1.text(bar.get_x() + bar.get_width()/2, v + 0.5,
                f'{v:.1f}', ha='center', fontsize=8)

    # Chart 2: Result count vs Latency (scatter)
    ax2.scatter(counts, latencies, s=100, c='#3b82f6', zorder=5)
    for i, r in enumerate(results):
        ax2.annotate(r['query'] if r['query'] != '(none)' else 'none',
                    (counts[i], latencies[i]),
                    textcoords='offset points', xytext=(5, 5), fontsize=8)
    ax2.set_xlabel('Result Count')
    ax2.set_ylabel('Median Latency (ms)')
    ax2.set_title('Latency vs Result Count')
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()
    path = os.path.join(args.output, 'search_benchmark.png')
    plt.savefig(path, dpi=150)
    plt.close()
    print(f'Chart saved: {path}')

except ImportError:
    print('matplotlib not installed — CSV saved, skipping charts')
