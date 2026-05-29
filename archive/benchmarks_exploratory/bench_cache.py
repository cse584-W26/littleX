"""Cache behavior benchmark — partial warmth and temporal locality.

Tests cache behavior beyond fully-warm vs fully-cold:
  1. Partial cache warmth: User A warms cache, then User B (with overlapping
     follows) loads feed — measures shared cache benefit
  2. Temporal locality: Load feed, wait N seconds, load again — measures
     how cache state degrades over time

Usage:
    python bench_cache.py -u http://localhost:8080 -r 5
    python bench_cache.py -u http://localhost:8080 -r 10 --output cache_results
"""

from core import parser, LittleXAPI
import json
import statistics
import csv
import os
import time

parser.description = 'Cache behavior benchmark (partial warmth, temporal locality)'
parser.add_argument('-r', '--runs', default=5, type=int,
                    help='Runs per scenario (default: 5)')
parser.add_argument('--shared-users', default=50, type=int,
                    help='Number of shared followed users (default: 50)')
parser.add_argument('--unique-users', default=50, type=int,
                    help='Number of unique followed users per reader (default: 50)')
parser.add_argument('--wait-times', default='0,1,5,10,30',
                    help='Wait times in seconds for temporal test (default: 0,1,5,10,30)')
parser.add_argument('--output', default='cache_results',
                    help='Output directory')
args = parser.parse_args()

PASSWORD = 'testte'
os.makedirs(args.output, exist_ok=True)

api = LittleXAPI(args.url)


def measure_ms(fn, retries=3):
    for attempt in range(retries):
        try:
            start = time.perf_counter()
            result = fn()
            return (time.perf_counter() - start) * 1000, result
        except Exception as e:
            if attempt < retries - 1:
                print(f'    Retry {attempt+1}/{retries} after error: {type(e).__name__}')
                time.sleep(2)
            else:
                raise


# ============================================================
# 1. Partial Cache Warmth
# ============================================================
print('=' * 60)
print('1. PARTIAL CACHE WARMTH')
print(f'   {args.shared_users} shared + {args.unique_users} unique follows each')
print('=' * 60)

# Create shared users (both A and B follow these)
print('\n  Creating shared users...')
shared_ids = []
for i in range(args.shared_users):
    sapi = LittleXAPI(args.url)
    uid = sapi.create_user(f'shared_{i}@bench.com', PASSWORD, f'Shared_{i}')
    for t in range(3):
        sapi.create_tweet(f'Shared user {i} tweet {t}')
    shared_ids.append(uid)
    if (i + 1) % 20 == 0:
        print(f'    {i+1}/{args.shared_users}')

# Create unique users for A
print('  Creating unique users for User A...')
unique_a_ids = []
for i in range(args.unique_users):
    uapi = LittleXAPI(args.url)
    uid = uapi.create_user(f'unique_a_{i}@bench.com', PASSWORD, f'UniqueA_{i}')
    for t in range(3):
        uapi.create_tweet(f'UniqueA {i} tweet {t}')
    unique_a_ids.append(uid)

# Create unique users for B
print('  Creating unique users for User B...')
unique_b_ids = []
for i in range(args.unique_users):
    uapi = LittleXAPI(args.url)
    uid = uapi.create_user(f'unique_b_{i}@bench.com', PASSWORD, f'UniqueB_{i}')
    for t in range(3):
        uapi.create_tweet(f'UniqueB {i} tweet {t}')
    unique_b_ids.append(uid)

# Create User A and B
user_a = LittleXAPI(args.url)
user_a.create_user('cache_a@bench.com', PASSWORD, 'CacheUserA')
for uid in shared_ids + unique_a_ids:
    user_a.follow_user(uid)

user_b = LittleXAPI(args.url)
user_b.create_user('cache_b@bench.com', PASSWORD, 'CacheUserB')
for uid in shared_ids + unique_b_ids:
    user_b.follow_user(uid)

total_follows = args.shared_users + args.unique_users
overlap_pct = args.shared_users / total_follows * 100

print(f'  Setup complete. Follow overlap: {overlap_pct:.0f}%')
print()

partial_results = []

# Baseline: fully cold for B
print(f'  Measuring cold baseline for User B...')
cold_b_times = []
for i in range(args.runs):
    user_b.clear_cache()
    ms, _ = measure_ms(lambda: user_b.load_feed())
    cold_b_times.append(ms)

cold_b_med = statistics.median(cold_b_times)
print(f'    Cold B: med={cold_b_med:.1f}ms')

# Fully warm for B
print(f'  Measuring warm baseline for User B...')
user_b.load_feed()  # warm up
warm_b_times = []
for i in range(args.runs):
    ms, _ = measure_ms(lambda: user_b.load_feed())
    warm_b_times.append(ms)

warm_b_med = statistics.median(warm_b_times)
print(f'    Warm B: med={warm_b_med:.1f}ms')

# Partial: A warms cache, then B loads (shares some cached nodes)
print(f'  Measuring partial warmth (A warms, then B reads)...')
partial_b_times = []
for i in range(args.runs):
    user_b.clear_cache()  # clear all
    user_a.load_feed()     # A warms cache (shared users get cached)
    ms, _ = measure_ms(lambda: user_b.load_feed())
    partial_b_times.append(ms)

partial_b_med = statistics.median(partial_b_times)
print(f'    Partial B: med={partial_b_med:.1f}ms')

print(f'\n  Summary:')
print(f'    Cold:    {cold_b_med:.1f}ms')
print(f'    Partial: {partial_b_med:.1f}ms  '
      f'({(1 - partial_b_med/cold_b_med)*100:.1f}% faster than cold)')
print(f'    Warm:    {warm_b_med:.1f}ms  '
      f'({(1 - warm_b_med/cold_b_med)*100:.1f}% faster than cold)')

partial_results.append({
    'scenario': 'Cold (baseline)',
    'overlap_pct': overlap_pct,
    'median_ms': round(cold_b_med, 1),
    'mean_ms': round(statistics.mean(cold_b_times), 1),
})
partial_results.append({
    'scenario': f'Partial ({overlap_pct:.0f}% overlap)',
    'overlap_pct': overlap_pct,
    'median_ms': round(partial_b_med, 1),
    'mean_ms': round(statistics.mean(partial_b_times), 1),
})
partial_results.append({
    'scenario': 'Warm (baseline)',
    'overlap_pct': overlap_pct,
    'median_ms': round(warm_b_med, 1),
    'mean_ms': round(statistics.mean(warm_b_times), 1),
})


# ============================================================
# 2. Temporal Locality
# ============================================================
print()
print('=' * 60)
print('2. TEMPORAL LOCALITY')
print('=' * 60)

wait_times = [int(x) for x in args.wait_times.split(',')]
temporal_results = []

# Use User A for this test
for wait_sec in wait_times:
    print(f'\n  Wait time: {wait_sec}s...')
    times = []
    for i in range(args.runs):
        # Clear and warm the cache
        user_a.clear_cache()
        user_a.load_feed()

        # Wait
        if wait_sec > 0:
            time.sleep(wait_sec)

        # Load again and measure
        ms, _ = measure_ms(lambda: user_a.load_feed())
        times.append(ms)

    med = statistics.median(times)
    print(f'    Latency after {wait_sec}s: med={med:.1f}ms  '
          f'mean={statistics.mean(times):.1f}ms')

    temporal_results.append({
        'wait_seconds': wait_sec,
        'median_ms': round(med, 1),
        'mean_ms': round(statistics.mean(times), 1),
        'min_ms': round(min(times), 1),
        'max_ms': round(max(times), 1),
    })

# Write CSVs
csv_path1 = os.path.join(args.output, 'partial_warmth.csv')
with open(csv_path1, 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=partial_results[0].keys())
    writer.writeheader()
    writer.writerows(partial_results)
print(f'\nCSV saved to {csv_path1}')

csv_path2 = os.path.join(args.output, 'temporal_locality.csv')
with open(csv_path2, 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=temporal_results[0].keys())
    writer.writeheader()
    writer.writerows(temporal_results)
print(f'CSV saved to {csv_path2}')

# Generate charts
try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))

    # Chart 1: Partial warmth comparison
    labels = [r['scenario'] for r in partial_results]
    times = [r['median_ms'] for r in partial_results]
    colors = ['#ef4444', '#f59e0b', '#22c55e']
    bars = ax1.bar(labels, times, color=colors)
    ax1.set_ylabel('Median Latency (ms)')
    ax1.set_title(f'Partial Cache Warmth ({overlap_pct:.0f}% follow overlap)')
    for bar, v in zip(bars, times):
        ax1.text(bar.get_x() + bar.get_width()/2, v + 1,
                f'{v:.1f}ms', ha='center', fontweight='bold')

    # Chart 2: Temporal locality
    wait_secs = [r['wait_seconds'] for r in temporal_results]
    latencies = [r['median_ms'] for r in temporal_results]
    ax2.plot(wait_secs, latencies, 'o-', color='#3b82f6', linewidth=2, markersize=8)
    ax2.fill_between(wait_secs,
                     [r['min_ms'] for r in temporal_results],
                     [r['max_ms'] for r in temporal_results],
                     alpha=0.2, color='#3b82f6')
    ax2.set_xlabel('Wait Time (seconds)')
    ax2.set_ylabel('Median Latency (ms)')
    ax2.set_title('Feed Latency After Idle Period')
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()
    path = os.path.join(args.output, 'cache_benchmark.png')
    plt.savefig(path, dpi=150)
    plt.close()
    print(f'Chart saved: {path}')

except ImportError:
    print('matplotlib not installed — CSV saved, skipping charts')
