"""Filter pushdown + topology index benchmark with INDEX ON vs OFF comparison.

Tests attribute-filtered queries and production feed-load paths with the
topology index toggled on and off. This isolates the value of filter pushdown
(pushing [-->(?:Type, attr == X)] to the DB) from the base SAM index.

Operations tested:
  1. global_profile  — [allroots()-->(?:Profile, jac_id == X)]   (needle in N profiles)
  2. global_tweet    — [allroots()-->(?:Profile)-->(?:Tweet, jac_id == X)]  (2-hop lookup)
  3. local_tweet     — [profile-->(?:Tweet, jac_id == X)]         (N tweets on one profile)
  4. load_feed_production — full feed load (type filter pushdown path)

Each operation is run with INDEX OFF and INDEX ON at multiple scales,
producing speedup ratios that show where the index + filter pushdown helps.

Usage:
    python bench_pushdown_index.py -u http://localhost:8080 -r 5
    python bench_pushdown_index.py -u http://localhost:8080 -r 10 --output pushdown_results
"""

from core import parser, LittleXAPI
import json
import statistics
import csv
import os
import time

parser.description = 'Filter pushdown benchmark with INDEX ON vs OFF'
parser.add_argument('-r', '--runs', default=5, type=int,
                    help='Timed runs per configuration')
parser.add_argument('--output', default='pushdown_index_results',
                    help='Output directory for CSV and charts')
parser.add_argument('--user-counts', default='50,200,500',
                    help='Number of users for global lookup tests')
parser.add_argument('--tweet-counts', default='50,200,500',
                    help='Number of tweets for local lookup tests')
parser.add_argument('--feed-configs', default='50:5,200:10,500:5',
                    help='fan_out:selectivity_pct pairs for feed test')
args = parser.parse_args()

PASSWORD = 'testte'
os.makedirs(args.output, exist_ok=True)


def bench_pushdown_call(api, operation, target_id='', clear_before=False, index_enabled=''):
    """Call the bench_pushdown walker and return the report."""
    r = api.session.post('/walker/bench_pushdown', data=json.dumps({
        'operation': operation,
        'target_id': target_id,
        'clear_before': clear_before,
        'index_enabled': index_enabled,
    }))
    return r.json()['data']['reports'][0]


def cold_pushdown(api, operation, target_id, index_enabled):
    """Clear cache, then run bench_pushdown."""
    api.clear_cache()
    return bench_pushdown_call(api, operation, target_id,
                               clear_before=False, index_enabled=index_enabled)


results = []

# ============================================================
# 1. GLOBAL PROFILE LOOKUP — [allroots()-->(?:Profile, jac_id == X)]
#    Real-world: follow_user finding a target profile among N users
# ============================================================
print('=' * 70)
print('1. GLOBAL PROFILE LOOKUP')
print('   Query: [allroots()-->(?:Profile, jac_id == X)]')
print('   Real-world: follow_user — find one profile among N users')
print('=' * 70)

user_counts = [int(x) for x in args.user_counts.split(',')]

for n_users in user_counts:
    print(f'\n  Setting up {n_users} users...')

    # Create N users
    user_ids = []
    for i in range(n_users):
        uid = api.create_user(f'pd_gp_{n_users}_{i}@b.com', PASSWORD, f'PD_GP_{n_users}_{i}')
        user_ids.append(uid)
        if (i + 1) % 100 == 0:
            print(f'    {i+1}/{n_users}')

    # Pick a target in the middle of the list (worst case for linear scan)
    target_id = user_ids[len(user_ids) // 2]

    # Create a bench user
    bench_api = LittleXAPI(args.url)
    bench_api.create_user(f'pd_gp_bench_{n_users}@b.com', PASSWORD, f'PD_GP_Bench_{n_users}')

    # Warm up
    cold_pushdown(bench_api, 'global_profile', target_id, 'false')

    # INDEX OFF runs
    off_times = []
    off_l1 = 0
    for i in range(args.runs):
        r = cold_pushdown(bench_api, 'global_profile', target_id, 'false')
        off_times.append(r['ms_query'])
        off_l1 = r['l1_after']

    # INDEX ON runs
    on_times = []
    on_l1 = 0
    for i in range(args.runs):
        r = cold_pushdown(bench_api, 'global_profile', target_id, 'true')
        on_times.append(r['ms_query'])
        on_l1 = r['l1_after']

    off_med = statistics.median(off_times)
    on_med = statistics.median(on_times)
    speedup = off_med / on_med if on_med > 0 else float('inf')

    print(f'  global_profile ({n_users} users):')
    print(f'    OFF: {off_med:.1f}ms (L1={off_l1})  ON: {on_med:.1f}ms (L1={on_l1})  Speedup: {speedup:.1f}x')

    results.append({
        'operation': 'global_profile',
        'scale': f'{n_users} users',
        'n': n_users,
        'off_median_ms': round(off_med, 3),
        'off_mean_ms': round(statistics.mean(off_times), 3),
        'on_median_ms': round(on_med, 3),
        'on_mean_ms': round(statistics.mean(on_times), 3),
        'speedup': round(speedup, 2),
        'off_l1': off_l1,
        'on_l1': on_l1,
    })


# ============================================================
# 2. GLOBAL TWEET LOOKUP — [allroots()-->(?:Profile)-->(?:Tweet, jac_id == X)]
#    Real-world: like_tweet / find_tweet — 2-hop global search
# ============================================================
print('\n' + '=' * 70)
print('2. GLOBAL TWEET LOOKUP')
print('   Query: [allroots()-->(?:Profile)-->(?:Tweet, jac_id == X)]')
print('   Real-world: like_tweet — find one tweet among all users\' tweets')
print('=' * 70)

for n_users in user_counts:
    print(f'\n  Setting up {n_users} users with 5 tweets each...')

    tweet_ids = []
    for i in range(n_users):
        tweet_api = LittleXAPI(args.url)
        tweet_api.create_user(f'pd_gt_{n_users}_{i}@b.com', PASSWORD, f'PD_GT_{n_users}_{i}')
        for t in range(5):
            tid = tweet_api.create_tweet(f'Pushdown global tweet {n_users}_{i}_{t}')
            tweet_ids.append(tid)
        if (i + 1) % 100 == 0:
            print(f'    {i+1}/{n_users}')

    total_tweets = len(tweet_ids)
    target_tweet = tweet_ids[len(tweet_ids) // 2]

    bench_api = LittleXAPI(args.url)
    bench_api.create_user(f'pd_gt_bench_{n_users}@b.com', PASSWORD, f'PD_GT_Bench_{n_users}')

    # Warm up
    cold_pushdown(bench_api, 'global_tweet', target_tweet, 'false')

    # INDEX OFF
    off_times = []
    off_l1 = 0
    for i in range(args.runs):
        r = cold_pushdown(bench_api, 'global_tweet', target_tweet, 'false')
        off_times.append(r['ms_query'])
        off_l1 = r['l1_after']

    # INDEX ON
    on_times = []
    on_l1 = 0
    for i in range(args.runs):
        r = cold_pushdown(bench_api, 'global_tweet', target_tweet, 'true')
        on_times.append(r['ms_query'])
        on_l1 = r['l1_after']

    off_med = statistics.median(off_times)
    on_med = statistics.median(on_times)
    speedup = off_med / on_med if on_med > 0 else float('inf')

    print(f'  global_tweet ({n_users} users, {total_tweets} tweets):')
    print(f'    OFF: {off_med:.1f}ms (L1={off_l1})  ON: {on_med:.1f}ms (L1={on_l1})  Speedup: {speedup:.1f}x')

    results.append({
        'operation': 'global_tweet',
        'scale': f'{n_users} users ({total_tweets} tweets)',
        'n': total_tweets,
        'off_median_ms': round(off_med, 3),
        'off_mean_ms': round(statistics.mean(off_times), 3),
        'on_median_ms': round(on_med, 3),
        'on_mean_ms': round(statistics.mean(on_times), 3),
        'speedup': round(speedup, 2),
        'off_l1': off_l1,
        'on_l1': on_l1,
    })


# ============================================================
# 3. LOCAL TWEET LOOKUP — [profile-->(?:Tweet, jac_id == X)]
#    Real-world: delete_tweet — find specific tweet among user's N tweets
# ============================================================
print('\n' + '=' * 70)
print('3. LOCAL TWEET LOOKUP')
print('   Query: [profile-->(?:Tweet, jac_id == X)]')
print('   Real-world: delete_tweet — find one tweet among user\'s N tweets')
print('=' * 70)

tweet_counts = [int(x) for x in args.tweet_counts.split(',')]

for n_tweets in tweet_counts:
    print(f'\n  Creating user with {n_tweets} tweets...')

    del_api = LittleXAPI(args.url)
    del_api.create_user(f'pd_lt_{n_tweets}@b.com', PASSWORD, f'PD_LT_{n_tweets}')

    tweet_ids = []
    for i in range(n_tweets):
        tid = del_api.create_tweet(f'Pushdown local tweet {n_tweets}_{i}')
        tweet_ids.append(tid)
        if (i + 1) % 100 == 0:
            print(f'    {i+1}/{n_tweets}')

    target_tweet = tweet_ids[len(tweet_ids) // 2]

    # Warm up
    cold_pushdown(del_api, 'local_tweet', target_tweet, 'false')

    # INDEX OFF
    off_times = []
    off_l1 = 0
    for i in range(args.runs):
        r = cold_pushdown(del_api, 'local_tweet', target_tweet, 'false')
        off_times.append(r['ms_query'])
        off_l1 = r['l1_after']

    # INDEX ON
    on_times = []
    on_l1 = 0
    for i in range(args.runs):
        r = cold_pushdown(del_api, 'local_tweet', target_tweet, 'true')
        on_times.append(r['ms_query'])
        on_l1 = r['l1_after']

    off_med = statistics.median(off_times)
    on_med = statistics.median(on_times)
    speedup = off_med / on_med if on_med > 0 else float('inf')

    print(f'  local_tweet ({n_tweets} tweets):')
    print(f'    OFF: {off_med:.1f}ms (L1={off_l1})  ON: {on_med:.1f}ms (L1={on_l1})  Speedup: {speedup:.1f}x')

    results.append({
        'operation': 'local_tweet',
        'scale': f'{n_tweets} tweets',
        'n': n_tweets,
        'off_median_ms': round(off_med, 3),
        'off_mean_ms': round(statistics.mean(off_times), 3),
        'on_median_ms': round(on_med, 3),
        'on_mean_ms': round(statistics.mean(on_times), 3),
        'speedup': round(speedup, 2),
        'off_l1': off_l1,
        'on_l1': on_l1,
    })


# ============================================================
# 4. PRODUCTION FEED LOAD — full load_feed traversal
#    Real-world: user opens home feed (the #1 most common operation)
#    Tests type filter pushdown for [-->(?:Tweet)] and [->:Follow:->(?:Profile)]
# ============================================================
print('\n' + '=' * 70)
print('4. PRODUCTION FEED LOAD')
print('   Queries: [profile-->(?:Tweet)] + [profile->:Follow:->(?:Profile)-->(?:Tweet)]')
print('   Real-world: user opens home feed')
print('=' * 70)

feed_configs = []
for pair in args.feed_configs.split(','):
    fan_out, sel_pct = pair.split(':')
    feed_configs.append((int(fan_out), int(sel_pct)))

for fan_out, sel_pct in feed_configs:
    n_tweets = max(1, fan_out * sel_pct // 100)
    n_channels = fan_out - n_tweets

    print(f'\n  Setting up: fan_out={fan_out}, tweets={n_tweets}, channels={n_channels} ({sel_pct}% selectivity)')

    feed_api = LittleXAPI(args.url)
    feed_api.create_user(f'pd_feed_{fan_out}_{sel_pct}@b.com', PASSWORD,
                         f'PD_Feed_{fan_out}_{sel_pct}')

    # Create tweets
    for i in range(n_tweets):
        feed_api.create_tweet(f'Feed pushdown tweet {fan_out}_{sel_pct}_{i}')

    # Create channels (noise)
    for i in range(n_channels):
        feed_api.session.post('/walker/create_channel', data=json.dumps({
            'name': f'pd_ch_{fan_out}_{sel_pct}_{i}',
            'description': 'Noise channel'
        }))

    if (n_tweets + n_channels) % 50 == 0 or True:
        print(f'    Setup complete: {n_tweets} tweets + {n_channels} channels')

    # Warm up
    cold_pushdown(feed_api, 'load_feed_production', '', 'false')

    # INDEX OFF
    off_times = []
    off_l1 = 0
    for i in range(args.runs):
        r = cold_pushdown(feed_api, 'load_feed_production', '', 'false')
        off_times.append(r['ms_query'])
        off_l1 = r['l1_after']

    # INDEX ON
    on_times = []
    on_l1 = 0
    for i in range(args.runs):
        r = cold_pushdown(feed_api, 'load_feed_production', '', 'true')
        on_times.append(r['ms_query'])
        on_l1 = r['l1_after']

    off_med = statistics.median(off_times)
    on_med = statistics.median(on_times)
    speedup = off_med / on_med if on_med > 0 else float('inf')

    print(f'  load_feed (fan_out={fan_out}, {sel_pct}% sel):')
    print(f'    OFF: {off_med:.1f}ms (L1={off_l1})  ON: {on_med:.1f}ms (L1={on_l1})  Speedup: {speedup:.1f}x')

    results.append({
        'operation': 'load_feed_production',
        'scale': f'fan={fan_out} sel={sel_pct}%',
        'n': fan_out,
        'off_median_ms': round(off_med, 3),
        'off_mean_ms': round(statistics.mean(off_times), 3),
        'on_median_ms': round(on_med, 3),
        'on_mean_ms': round(statistics.mean(on_times), 3),
        'speedup': round(speedup, 2),
        'off_l1': off_l1,
        'on_l1': on_l1,
    })


# ============================================================
# Write CSV
# ============================================================
csv_path = os.path.join(args.output, 'results.csv')
with open(csv_path, 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=results[0].keys())
    writer.writeheader()
    writer.writerows(results)
print(f'\nCSV saved to {csv_path}')


# ============================================================
# Print summary table
# ============================================================
print('\n' + '=' * 70)
print('SUMMARY')
print('=' * 70)
print(f'{"Operation":<25} {"Scale":<30} {"OFF (ms)":>10} {"ON (ms)":>10} {"Speedup":>10} {"L1 OFF":>8} {"L1 ON":>8}')
print('-' * 101)
for r in results:
    print(f'{r["operation"]:<25} {r["scale"]:<30} {r["off_median_ms"]:>10.1f} {r["on_median_ms"]:>10.1f} '
          f'{r["speedup"]:>9.1f}x {r["off_l1"]:>8} {r["on_l1"]:>8}')


# ============================================================
# SQLAlchemy comparison reference (from existing benchmark data)
# ============================================================
print('\n' + '=' * 70)
print('SQLALCHEMY REFERENCE (from prior benchmarks)')
print('=' * 70)
print('  follow_user:  50 users → 19.9ms,  200 users → 60.4ms')
print('  like_tweet:   250 tweets → 75.1ms, 1000 tweets → 112.8ms')
print('  delete_tweet: 50-500 tweets → ~113ms (constant, PK lookup)')
print('  load_feed:    fan=50 → 92ms, fan=200 → 386ms, fan=500 → 1010ms')
print()
print('Compare your INDEX ON results above against these baselines.')
print('The speedup of INDEX ON over INDEX OFF shows the filter pushdown value.')


# ============================================================
# Generate charts
# ============================================================
try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np

    operations = ['global_profile', 'global_tweet', 'local_tweet', 'load_feed_production']
    titles = [
        'Global Profile Lookup\n[allroots()-->(?:Profile, jac_id==X)]',
        'Global Tweet Lookup\n[allroots()-->(?:Profile)-->(?:Tweet, jac_id==X)]',
        'Local Tweet Lookup\n[profile-->(?:Tweet, jac_id==X)]',
        'Production Feed Load\n[profile-->(?:Tweet)] + follow traversal',
    ]

    fig, axes = plt.subplots(2, 2, figsize=(16, 12))
    axes = axes.flatten()

    for ax, op, title in zip(axes, operations, titles):
        op_data = [r for r in results if r['operation'] == op]
        if not op_data:
            ax.set_visible(False)
            continue

        x_labels = [r['scale'] for r in op_data]
        off_vals = [r['off_median_ms'] for r in op_data]
        on_vals = [r['on_median_ms'] for r in op_data]
        speedups = [r['speedup'] for r in op_data]

        x = np.arange(len(x_labels))
        width = 0.35

        bars_off = ax.bar(x - width/2, off_vals, width, label='INDEX OFF', color='#ef4444', alpha=0.8)
        bars_on = ax.bar(x + width/2, on_vals, width, label='INDEX ON', color='#22c55e', alpha=0.8)

        ax.set_xticks(x)
        ax.set_xticklabels(x_labels, fontsize=8, rotation=15, ha='right')
        ax.set_ylabel('Cold Start Latency (ms)')
        ax.set_title(title, fontsize=10)
        ax.legend(fontsize=8)
        ax.grid(True, alpha=0.3, axis='y')

        # Annotate speedups
        for i, (off_v, on_v, sp) in enumerate(zip(off_vals, on_vals, speedups)):
            ax.annotate(f'{sp:.1f}x', (i, max(off_v, on_v)),
                       textcoords="offset points", xytext=(0, 8),
                       ha='center', fontsize=9, fontweight='bold', color='#3b82f6')

        # Use log scale if range is large
        if max(off_vals) > 10 * min(on_vals + [0.1]):
            ax.set_yscale('log')

    plt.suptitle('Filter Pushdown + Topology Index: INDEX ON vs OFF', fontsize=14, fontweight='bold')
    plt.tight_layout()
    chart_path = os.path.join(args.output, 'pushdown_index_comparison.png')
    plt.savefig(chart_path, dpi=150)
    plt.close()
    print(f'Chart saved: {chart_path}')

    # ---- Chart 2: L1 nodes comparison ----
    fig, axes2 = plt.subplots(2, 2, figsize=(16, 12))
    axes2 = axes2.flatten()

    for ax, op, title in zip(axes2, operations, titles):
        op_data = [r for r in results if r['operation'] == op]
        if not op_data:
            ax.set_visible(False)
            continue

        x_labels = [r['scale'] for r in op_data]
        off_l1s = [r['off_l1'] for r in op_data]
        on_l1s = [r['on_l1'] for r in op_data]

        x = np.arange(len(x_labels))
        width = 0.35

        ax.bar(x - width/2, off_l1s, width, label='INDEX OFF', color='#ef4444', alpha=0.8)
        ax.bar(x + width/2, on_l1s, width, label='INDEX ON', color='#22c55e', alpha=0.8)

        ax.set_xticks(x)
        ax.set_xticklabels(x_labels, fontsize=8, rotation=15, ha='right')
        ax.set_ylabel('L1 Nodes Loaded')
        ax.set_title(title, fontsize=10)
        ax.legend(fontsize=8)
        ax.grid(True, alpha=0.3, axis='y')

        for i, (off_v, on_v) in enumerate(zip(off_l1s, on_l1s)):
            if off_v > 0:
                reduction = (1 - on_v / off_v) * 100
                ax.annotate(f'-{reduction:.0f}%', (i, max(off_v, on_v)),
                           textcoords="offset points", xytext=(0, 8),
                           ha='center', fontsize=9, fontweight='bold', color='#3b82f6')

    plt.suptitle('Memory Selectivity: L1 Nodes Loaded (INDEX ON vs OFF)', fontsize=14, fontweight='bold')
    plt.tight_layout()
    l1_path = os.path.join(args.output, 'pushdown_l1_comparison.png')
    plt.savefig(l1_path, dpi=150)
    plt.close()
    print(f'Chart saved: {l1_path}')

    print(f'\nAll charts saved to {args.output}/')

except ImportError:
    print('matplotlib not installed — CSV saved, skipping charts')
    print('Install with: pip install matplotlib')
