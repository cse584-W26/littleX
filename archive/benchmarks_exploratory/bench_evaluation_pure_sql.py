"""Fan-out evaluation for the pure-Flask SQLAlchemy backend.

Equivalent shape to littleX_sqlalchemy_jac/benchmarks/bench_evaluation.py, but
targets the pure backend in littleX_sqlalchemy/ — uses only basic CRUD walkers
(/user/register, /walker/setup_profile, /walker/create_tweet, /walker/follow_user,
/walker/load_feed) so it does not need any Jac-specific endpoints.

Measures end-to-end load_feed latency as fan-out scales.

Usage:
    python bench_evaluation_pure_sql.py -u http://localhost:8000 -r 5
"""

from core import parser, LittleXAPI
import statistics
import csv
import os
import time

parser.description = 'Pure SQLAlchemy fan-out evaluation'
parser.add_argument('-r', '--runs', default=5, type=int,
                    help='Timed runs per configuration')
parser.add_argument('--output', default='eval_results_pure_sql',
                    help='Output directory for CSV and chart')
args = parser.parse_args()

api = LittleXAPI(args.url)
PASSWORD = 'pw'
os.makedirs(args.output, exist_ok=True)

# (fan_out, tweets_per_followee). Total feed size = fan_out * tweets_per_followee.
CONFIGS = [
    (50, 3),
    (100, 3),
    (200, 3),
    (300, 3),
    (500, 3),
]

results = []

print(f'Pure SQLAlchemy fan-out evaluation')
print(f'Configs: {len(CONFIGS)}, runs/config: {args.runs}')
print(f'Backend: {args.url}')
print(f'Output:  {args.output}/')
print()

# Wipe DB so reruns start clean. /walker/clear_data needs an Authorization header,
# so register a throwaway user first.
try:
    api.create_user('reset@b.com', PASSWORD, 'Reset')
    api.clear_data()
    print('Database reset.')
except Exception as e:
    print(f'(reset skipped: {e})')

for idx, (fan_out, tweets_per) in enumerate(CONFIGS):
    expected_tweets = fan_out * tweets_per
    print(f'[{idx+1}/{len(CONFIGS)}] fan_out={fan_out}, tweets_per_followee={tweets_per}, '
          f'expected_feed~={expected_tweets}')

    # Create followees, each with `tweets_per` tweets.
    followee_ids = []
    setup_start = time.perf_counter()
    for i in range(fan_out):
        uid = api.create_user(f'eval{idx}_f{i}@b.com', PASSWORD, f'Eval{idx}_F{i}')
        for t in range(tweets_per):
            api.create_tweet(f'Eval{idx} followee{i} tweet{t}')
        followee_ids.append(uid)
        if (i + 1) % 100 == 0:
            print(f'  setup: {i+1}/{fan_out} followees')

    # Bench user follows everyone.
    api.create_user(f'eval_bench_{idx}@b.com', PASSWORD, f'EvalBench_{idx}')
    for uid in followee_ids:
        api.follow_user(uid)
    setup_ms = (time.perf_counter() - setup_start) * 1000
    print(f'  setup complete in {setup_ms:.0f}ms')

    # Warm up.
    api.load_feed()

    # Timed runs.
    times = []
    feed_lens = []
    for _ in range(args.runs):
        s = time.perf_counter()
        r = api.load_feed()
        times.append((time.perf_counter() - s) * 1000)
        reports = r.json()['data']['reports']
        feed_lens.append(len(reports))

    med = statistics.median(times)
    print(f'  load_feed: med={med:.1f}ms  mean={statistics.mean(times):.1f}ms  '
          f'min={min(times):.1f}ms  max={max(times):.1f}ms  feed_len={feed_lens[0]}')
    print()

    results.append({
        'fan_out': fan_out,
        'tweets_per_followee': tweets_per,
        'expected_tweets': expected_tweets,
        'feed_len': feed_lens[0],
        'setup_ms': round(setup_ms, 1),
        'median_ms': round(med, 3),
        'mean_ms': round(statistics.mean(times), 3),
        'min_ms': round(min(times), 3),
        'max_ms': round(max(times), 3),
    })

csv_path = os.path.join(args.output, 'results.csv')
with open(csv_path, 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=results[0].keys())
    writer.writeheader()
    writer.writerows(results)
print(f'CSV saved: {csv_path}')

try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))
    x = [r['fan_out'] for r in results]
    y = [r['median_ms'] for r in results]

    ax1.plot(x, y, 'o-', color='#3b82f6', linewidth=2, markersize=8)
    ax1.set_xlabel('Fan-out (followed users)')
    ax1.set_ylabel('Median load_feed Latency (ms)')
    ax1.set_title('Pure SQLAlchemy + Postgres: load_feed vs Fan-out')
    ax1.grid(True, alpha=0.3)
    for xi, yi in zip(x, y):
        ax1.annotate(f'{yi:.1f}ms', (xi, yi), textcoords='offset points',
                     xytext=(0, 10), ha='center', fontsize=9)

    feed_x = [r['feed_len'] for r in results]
    ax2.plot(feed_x, y, 'o-', color='#22c55e', linewidth=2, markersize=8)
    ax2.set_xlabel('Tweets in Feed')
    ax2.set_ylabel('Median Latency (ms)')
    ax2.set_title('Latency vs Feed Size')
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()
    chart_path = os.path.join(args.output, 'evaluation.png')
    plt.savefig(chart_path, dpi=150)
    plt.close()
    print(f'Chart saved: {chart_path}')

except ImportError:
    print('matplotlib not installed — CSV saved, skipping chart')
