"""Write-then-read latency benchmark.

Measures how quickly a new tweet appears in a user's feed after posting,
and how follow operations affect feed content. Tests write propagation
and cache invalidation behavior.

Scenarios:
  1. Post tweet -> load own feed (warm cache)
  2. Post tweet -> clear cache -> load own feed (cold)
  3. User A posts -> User B (follower) loads feed (warm)
  4. User A posts -> clear cache -> User B loads feed (cold)
  5. Follow new user -> load feed (do their tweets appear?)

Usage:
    python bench_write_read.py -u http://localhost:8080 -r 10
"""

from core import parser, LittleXAPI
import json
import statistics
import csv
import os
import time

parser.description = 'Write-then-read latency benchmark'
parser.add_argument('-r', '--runs', default=10, type=int,
                    help='Runs per scenario (default: 10)')
parser.add_argument('--output', default='write_read_results',
                    help='Output directory')
args = parser.parse_args()

PASSWORD = 'testte'
os.makedirs(args.output, exist_ok=True)

print('Setting up users...')

# Create writer (User A)
writer_api = LittleXAPI(args.url)
writer_uid = writer_api.create_user('writer@bench.com', PASSWORD, 'WriterUser')

# Create some initial tweets
for i in range(5):
    writer_api.create_tweet(f'Initial tweet {i}')

# Create reader (User B) who follows writer
reader_api = LittleXAPI(args.url)
reader_uid = reader_api.create_user('reader@bench.com', PASSWORD, 'ReaderUser')
reader_api.follow_user(writer_uid)

# Create an unfollowed user (for follow-then-read test)
unfollowed_api = LittleXAPI(args.url)
unfollowed_uid = unfollowed_api.create_user('unfollowed@bench.com', PASSWORD, 'UnfollowedUser')
for i in range(10):
    unfollowed_api.create_tweet(f'Unfollowed tweet {i}')

print('Setup complete.\n')

results = []


def measure_ms(fn):
    """Run fn and return elapsed time in ms."""
    start = time.perf_counter()
    result = fn()
    return (time.perf_counter() - start) * 1000, result


# === Scenario 1: Post tweet -> load own feed (warm) ===
print(f'=== Scenario 1: Self write-then-read (warm cache) ({args.runs} runs) ===')
s1_write = []
s1_read = []
s1_found = []
for i in range(args.runs):
    # Warm up cache
    writer_api.load_feed()

    w_ms, _ = measure_ms(lambda: writer_api.create_tweet(f'S1 tweet {i} {time.time():.0f}'))
    r_ms, resp = measure_ms(lambda: writer_api.load_feed())

    feed = resp.json()['data']['reports'][0]
    found = any(f'S1 tweet {i}' in t['content'] for t in feed)

    s1_write.append(w_ms)
    s1_read.append(r_ms)
    s1_found.append(found)
    print(f'  Run {i+1}: write={w_ms:.1f}ms  read={r_ms:.1f}ms  found={found}')

print()

# === Scenario 2: Post tweet -> clear cache -> load own feed (cold) ===
print(f'=== Scenario 2: Self write-then-read (cold start) ({args.runs} runs) ===')
s2_write = []
s2_read = []
s2_found = []
for i in range(args.runs):
    w_ms, _ = measure_ms(lambda: writer_api.create_tweet(f'S2 tweet {i} {time.time():.0f}'))
    writer_api.clear_cache()
    r_ms, resp = measure_ms(lambda: writer_api.load_feed())

    feed = resp.json()['data']['reports'][0]
    found = any(f'S2 tweet {i}' in t['content'] for t in feed)

    s2_write.append(w_ms)
    s2_read.append(r_ms)
    s2_found.append(found)
    print(f'  Run {i+1}: write={w_ms:.1f}ms  read={r_ms:.1f}ms  found={found}')

print()

# === Scenario 3: Writer posts -> Reader loads feed (warm) ===
print(f'=== Scenario 3: Cross-user write-then-read (warm) ({args.runs} runs) ===')
s3_write = []
s3_read = []
s3_found = []
for i in range(args.runs):
    # Warm both caches
    writer_api.load_feed()
    reader_api.load_feed()

    w_ms, _ = measure_ms(lambda: writer_api.create_tweet(f'S3 tweet {i} {time.time():.0f}'))
    r_ms, resp = measure_ms(lambda: reader_api.load_feed())

    feed = resp.json()['data']['reports'][0]
    found = any(f'S3 tweet {i}' in t['content'] for t in feed)

    s3_write.append(w_ms)
    s3_read.append(r_ms)
    s3_found.append(found)
    print(f'  Run {i+1}: write={w_ms:.1f}ms  read={r_ms:.1f}ms  found={found}')

print()

# === Scenario 4: Writer posts -> clear cache -> Reader loads feed (cold) ===
print(f'=== Scenario 4: Cross-user write-then-read (cold) ({args.runs} runs) ===')
s4_write = []
s4_read = []
s4_found = []
for i in range(args.runs):
    w_ms, _ = measure_ms(lambda: writer_api.create_tweet(f'S4 tweet {i} {time.time():.0f}'))
    reader_api.clear_cache()
    r_ms, resp = measure_ms(lambda: reader_api.load_feed())

    feed = resp.json()['data']['reports'][0]
    found = any(f'S4 tweet {i}' in t['content'] for t in feed)

    s4_write.append(w_ms)
    s4_read.append(r_ms)
    s4_found.append(found)
    print(f'  Run {i+1}: write={w_ms:.1f}ms  read={r_ms:.1f}ms  found={found}')

print()

# === Scenario 5: Follow new user -> load feed ===
print(f'=== Scenario 5: Follow-then-read ({args.runs} runs) ===')
s5_follow = []
s5_read = []
s5_tweet_count_before = []
s5_tweet_count_after = []

# Create multiple users to follow across runs
follow_targets = []
for i in range(args.runs):
    ft_api = LittleXAPI(args.url)
    ft_uid = ft_api.create_user(f'followtarget_{i}@bench.com', PASSWORD, f'FollowTarget_{i}')
    for t in range(3):
        ft_api.create_tweet(f'FollowTarget {i} tweet {t}')
    follow_targets.append(ft_uid)

for i in range(args.runs):
    # Count tweets before follow
    resp_before = reader_api.load_feed()
    count_before = len(resp_before.json()['data']['reports'][0])

    f_ms, _ = measure_ms(lambda: reader_api.follow_user(follow_targets[i]))
    reader_api.clear_cache()
    r_ms, resp = measure_ms(lambda: reader_api.load_feed())
    count_after = len(resp.json()['data']['reports'][0])

    s5_follow.append(f_ms)
    s5_read.append(r_ms)
    s5_tweet_count_before.append(count_before)
    s5_tweet_count_after.append(count_after)
    new_tweets = count_after - count_before
    print(f'  Run {i+1}: follow={f_ms:.1f}ms  read={r_ms:.1f}ms  '
          f'tweets: {count_before}->{count_after} (+{new_tweets})')

print()

# === Summary ===
print('=' * 70)
print('RESULTS')
print('=' * 70)

def fmt(times):
    return (f'mean={statistics.mean(times):.1f}ms  '
            f'med={statistics.median(times):.1f}ms  '
            f'min={min(times):.1f}ms')

scenarios = [
    ('S1: Self write-read (warm)', s1_write, s1_read, s1_found),
    ('S2: Self write-read (cold)', s2_write, s2_read, s2_found),
    ('S3: Cross-user write-read (warm)', s3_write, s3_read, s3_found),
    ('S4: Cross-user write-read (cold)', s4_write, s4_read, s4_found),
]

for name, writes, reads, found in scenarios:
    visibility = sum(found) / len(found) * 100
    print(f'\n{name}:')
    print(f'  Write: {fmt(writes)}')
    print(f'  Read:  {fmt(reads)}')
    print(f'  Visibility: {visibility:.0f}% ({sum(found)}/{len(found)} found)')

print(f'\nS5: Follow-then-read:')
print(f'  Follow: {fmt(s5_follow)}')
print(f'  Read:   {fmt(s5_read)}')
avg_new = statistics.mean([a - b for a, b in zip(s5_tweet_count_after, s5_tweet_count_before)])
print(f'  Avg new tweets in feed: {avg_new:.1f}')

# Write CSV
csv_data = []
for name, writes, reads, found in scenarios:
    csv_data.append({
        'scenario': name,
        'write_mean_ms': round(statistics.mean(writes), 1),
        'write_median_ms': round(statistics.median(writes), 1),
        'read_mean_ms': round(statistics.mean(reads), 1),
        'read_median_ms': round(statistics.median(reads), 1),
        'visibility_pct': round(sum(found) / len(found) * 100, 0),
    })
csv_data.append({
    'scenario': 'S5: Follow-then-read',
    'write_mean_ms': round(statistics.mean(s5_follow), 1),
    'write_median_ms': round(statistics.median(s5_follow), 1),
    'read_mean_ms': round(statistics.mean(s5_read), 1),
    'read_median_ms': round(statistics.median(s5_read), 1),
    'visibility_pct': 100 if avg_new > 0 else 0,
})

csv_path = os.path.join(args.output, 'results.csv')
with open(csv_path, 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=csv_data[0].keys())
    writer.writeheader()
    writer.writerows(csv_data)
print(f'\nCSV saved to {csv_path}')

# Generate chart
try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))

    labels = ['S1\nSelf\nWarm', 'S2\nSelf\nCold', 'S3\nCross\nWarm', 'S4\nCross\nCold', 'S5\nFollow\nRead']
    write_meds = [round(statistics.median(w), 1) for w in [s1_write, s2_write, s3_write, s4_write, s5_follow]]
    read_meds = [round(statistics.median(r), 1) for r in [s1_read, s2_read, s3_read, s4_read, s5_read]]

    x = np.arange(len(labels))
    width = 0.35

    ax1.bar(x - width/2, write_meds, width, label='Write/Follow', color='#ef4444')
    ax1.bar(x + width/2, read_meds, width, label='Read (feed)', color='#3b82f6')
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.set_ylabel('Median Latency (ms)')
    ax1.set_title('Write-Then-Read Latency by Scenario')
    ax1.legend()

    visibility = [sum(f)/len(f)*100 for f in [s1_found, s2_found, s3_found, s4_found]]
    visibility.append(100 if avg_new > 0 else 0)
    colors = ['#22c55e' if v == 100 else '#f59e0b' if v > 50 else '#ef4444' for v in visibility]
    ax2.bar(x, visibility, color=colors)
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels)
    ax2.set_ylabel('Visibility (%)')
    ax2.set_title('Write Visibility (does new content appear in feed?)')
    ax2.set_ylim(0, 110)
    for i, v in enumerate(visibility):
        ax2.text(i, v + 2, f'{v:.0f}%', ha='center', fontweight='bold')

    plt.tight_layout()
    path = os.path.join(args.output, 'write_read_benchmark.png')
    plt.savefig(path, dpi=150)
    plt.close()
    print(f'Chart saved: {path}')

except ImportError:
    print('matplotlib not installed — CSV saved, skipping charts')
