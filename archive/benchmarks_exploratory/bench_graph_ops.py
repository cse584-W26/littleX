"""Graph operations benchmark — tests walkers beyond load_feed.

Benchmarks currently untested walkers:
  1. get_profile: Celebrity with many followers (inbound edge traversal)
  2. get_trending: Full graph scan across all users and tweets
  3. get_channels + get_channel_detail: Channel operations at scale
  4. delete_tweet: Needle-in-haystack search across channels

Usage:
    python bench_graph_ops.py -u http://localhost:8080 -r 5
    python bench_graph_ops.py -u http://localhost:8080 -r 10 --output graph_ops_results
"""

from core import parser, LittleXAPI
import json
import statistics
import csv
import os
import time

parser.description = 'Graph operations benchmark (beyond load_feed)'
parser.add_argument('-r', '--runs', default=5, type=int,
                    help='Timed runs per scenario')
parser.add_argument('--output', default='graph_ops_results',
                    help='Output directory')
parser.add_argument('--follower-counts', default='50,200,500,1000',
                    help='Comma-separated follower counts for celebrity test')
parser.add_argument('--tweet-counts', default='100,500,1000,5000',
                    help='Comma-separated tweet counts for trending test')
parser.add_argument('--channel-counts', default='10,50,100',
                    help='Comma-separated channel counts for channel test')
args = parser.parse_args()

PASSWORD = 'testte'
os.makedirs(args.output, exist_ok=True)

api = LittleXAPI(args.url)


def measure_ms(fn):
    start = time.perf_counter()
    result = fn()
    return (time.perf_counter() - start) * 1000, result


def run_timed(label, fn, runs):
    """Run fn multiple times and collect timing."""
    # Warm up
    fn()
    times = []
    for i in range(runs):
        ms, _ = measure_ms(fn)
        times.append(ms)
    return times


# ============================================================
# 1. get_profile — Celebrity with many followers
# ============================================================
print('=' * 60)
print('1. GET_PROFILE — Celebrity with varying follower counts')
print('=' * 60)

follower_counts = [int(x) for x in args.follower_counts.split(',')]
profile_results = []

for n_followers in follower_counts:
    print(f'\n  Setting up celebrity with {n_followers} followers...')

    # Create the celebrity
    celeb_email = f'celeb_{n_followers}@bench.com'
    celeb_api = LittleXAPI(args.url)
    celeb_uid = celeb_api.create_user(celeb_email, PASSWORD, f'Celebrity_{n_followers}')

    # Create some tweets for the celebrity
    for i in range(20):
        celeb_api.create_tweet(f'Celebrity {n_followers} tweet {i}')

    # Create followers
    for i in range(n_followers):
        follower_api = LittleXAPI(args.url)
        follower_api.create_user(
            f'fan_{n_followers}_{i}@bench.com', PASSWORD,
            f'Fan_{n_followers}_{i}'
        )
        follower_api.follow_user(celeb_uid)
        if (i + 1) % 100 == 0:
            print(f'    {i+1}/{n_followers} followers')

    # Benchmark get_profile for the celebrity
    print(f'  Benchmarking get_profile...')

    # Cold
    celeb_api.clear_cache()
    cold_times = []
    for i in range(args.runs):
        celeb_api.clear_cache()
        ms, resp = measure_ms(lambda: celeb_api.get_profile())
        data = resp.json()['data']['reports'][0]
        cold_times.append(ms)

    # Warm
    warm_times = run_timed('warm', lambda: celeb_api.get_profile(), args.runs)

    cold_med = statistics.median(cold_times)
    warm_med = statistics.median(warm_times)

    print(f'  Results ({n_followers} followers):')
    print(f'    Cold: med={cold_med:.1f}ms  mean={statistics.mean(cold_times):.1f}ms')
    print(f'    Warm: med={warm_med:.1f}ms  mean={statistics.mean(warm_times):.1f}ms')

    profile_results.append({
        'operation': 'get_profile',
        'parameter': f'{n_followers} followers',
        'n': n_followers,
        'cold_median_ms': round(cold_med, 1),
        'cold_mean_ms': round(statistics.mean(cold_times), 1),
        'warm_median_ms': round(warm_med, 1),
        'warm_mean_ms': round(statistics.mean(warm_times), 1),
    })


# ============================================================
# 2. get_trending — Full graph scan
# ============================================================
print()
print('=' * 60)
print('2. GET_TRENDING — Full graph scan at scale')
print('=' * 60)

tweet_counts = [int(x) for x in args.tweet_counts.split(',')]
trending_results = []

# Use a cumulative approach: create users with tweets, measure after each batch
hashtags = ['#tech', '#news', '#jac', '#jaseci', '#benchmark',
            '#coding', '#ai', '#ml', '#graph', '#scale']
total_tweets_so_far = 0

for target_count in tweet_counts:
    tweets_to_add = target_count - total_tweets_so_far
    if tweets_to_add <= 0:
        continue

    print(f'\n  Adding {tweets_to_add} tweets (total target: {target_count})...')

    # Create users with tweets to reach target
    tweets_per_user = 50
    users_needed = (tweets_to_add + tweets_per_user - 1) // tweets_per_user

    for u in range(users_needed):
        trend_api = LittleXAPI(args.url)
        trend_api.create_user(
            f'trend_{target_count}_{u}@bench.com', PASSWORD,
            f'TrendUser_{target_count}_{u}'
        )
        n = min(tweets_per_user, tweets_to_add - u * tweets_per_user)
        for t in range(n):
            tag = hashtags[(total_tweets_so_far + u * tweets_per_user + t) % len(hashtags)]
            trend_api.create_tweet(f'Trending tweet {tag} content {t}')
        if (u + 1) % 20 == 0:
            print(f'    Created {u+1}/{users_needed} users')

    total_tweets_so_far = target_count

    # Benchmark get_trending
    # Need any authenticated user
    trend_api.clear_cache()

    cold_times = []
    for i in range(args.runs):
        trend_api.clear_cache()
        ms, _ = measure_ms(lambda: trend_api.get_trending())
        cold_times.append(ms)

    warm_times = run_timed('warm', lambda: trend_api.get_trending(), args.runs)

    cold_med = statistics.median(cold_times)
    warm_med = statistics.median(warm_times)

    print(f'  Results ({target_count} tweets):')
    print(f'    Cold: med={cold_med:.1f}ms  mean={statistics.mean(cold_times):.1f}ms')
    print(f'    Warm: med={warm_med:.1f}ms  mean={statistics.mean(warm_times):.1f}ms')

    trending_results.append({
        'operation': 'get_trending',
        'parameter': f'{target_count} tweets',
        'n': target_count,
        'cold_median_ms': round(cold_med, 1),
        'cold_mean_ms': round(statistics.mean(cold_times), 1),
        'warm_median_ms': round(warm_med, 1),
        'warm_mean_ms': round(statistics.mean(warm_times), 1),
    })


# ============================================================
# 3. get_channels — Channel operations
# ============================================================
print()
print('=' * 60)
print('3. GET_CHANNELS — Channel listing at scale')
print('=' * 60)

channel_counts = [int(x) for x in args.channel_counts.split(',')]
channel_results = []
total_channels = 0

# Create a user for channel operations
ch_api = LittleXAPI(args.url)
ch_api.create_user('channelbench@bench.com', PASSWORD, 'ChannelBencher')

for target_count in channel_counts:
    channels_to_add = target_count - total_channels
    if channels_to_add <= 0:
        continue

    print(f'\n  Creating {channels_to_add} channels (total target: {target_count})...')
    channel_ids = []
    for c in range(channels_to_add):
        ch_id = ch_api.create_channel(
            f'BenchChannel_{total_channels + c}',
            f'Channel for benchmarking'
        )
        channel_ids.append(ch_id)

        # Add some posts to each channel
        for p in range(5):
            ch_api.create_channel_tweet(ch_id, f'Channel post {c}_{p}')

        if (c + 1) % 20 == 0:
            print(f'    {c+1}/{channels_to_add}')

    total_channels = target_count

    # Benchmark get_channels
    ch_api.clear_cache()

    cold_times = []
    for i in range(args.runs):
        ch_api.clear_cache()
        ms, _ = measure_ms(lambda: ch_api.get_channels())
        cold_times.append(ms)

    warm_times = run_timed('warm', lambda: ch_api.get_channels(), args.runs)

    cold_med = statistics.median(cold_times)
    warm_med = statistics.median(warm_times)

    print(f'  Results ({target_count} channels):')
    print(f'    Cold: med={cold_med:.1f}ms  mean={statistics.mean(cold_times):.1f}ms')
    print(f'    Warm: med={warm_med:.1f}ms  mean={statistics.mean(warm_times):.1f}ms')

    channel_results.append({
        'operation': 'get_channels',
        'parameter': f'{target_count} channels',
        'n': target_count,
        'cold_median_ms': round(cold_med, 1),
        'cold_mean_ms': round(statistics.mean(cold_times), 1),
        'warm_median_ms': round(warm_med, 1),
        'warm_mean_ms': round(statistics.mean(warm_times), 1),
    })

    # Also benchmark get_channel_detail for the last channel
    if channel_ids:
        last_ch_id = channel_ids[-1]

        detail_cold = []
        for i in range(args.runs):
            ch_api.clear_cache()
            ms, _ = measure_ms(lambda: ch_api.get_channel_detail(last_ch_id))
            detail_cold.append(ms)

        detail_warm = run_timed('warm', lambda: ch_api.get_channel_detail(last_ch_id), args.runs)

        channel_results.append({
            'operation': 'get_channel_detail',
            'parameter': f'{target_count} channels (5 posts)',
            'n': target_count,
            'cold_median_ms': round(statistics.median(detail_cold), 1),
            'cold_mean_ms': round(statistics.mean(detail_cold), 1),
            'warm_median_ms': round(statistics.median(detail_warm), 1),
            'warm_mean_ms': round(statistics.mean(detail_warm), 1),
        })


# ============================================================
# 4. delete_tweet — Needle in haystack
# ============================================================
print()
print('=' * 60)
print('4. DELETE_TWEET — Finding and deleting a specific tweet')
print('=' * 60)

del_api = LittleXAPI(args.url)
del_api.create_user('deletebench@bench.com', PASSWORD, 'DeleteBencher')

# Create channels with tweets
print('  Setting up channels and tweets...')
n_channels_del = 20
n_tweets_per_channel = 10
channel_tweet_ids = []
for c in range(n_channels_del):
    ch_id = del_api.create_channel(f'DelChannel_{c}', 'for deletion test')
    for t in range(n_tweets_per_channel):
        tid = del_api.create_channel_tweet(ch_id, f'DelChannel tweet {c}_{t}')
        channel_tweet_ids.append(tid)

# Also create regular tweets
regular_tweet_ids = []
for t in range(50):
    tid = del_api.create_tweet(f'Regular tweet {t} for deletion bench')
    regular_tweet_ids.append(tid)

print(f'  Created {len(regular_tweet_ids)} regular + {len(channel_tweet_ids)} channel tweets')

delete_results = []

# Delete regular tweets (should be faster)
print(f'  Benchmarking delete_tweet (regular)...')
del_regular_times = []
for i in range(min(args.runs, len(regular_tweet_ids))):
    tid = regular_tweet_ids[i]
    del_api.clear_cache()
    ms, _ = measure_ms(lambda: del_api.delete_tweet(tid))
    del_regular_times.append(ms)

# Delete channel tweets (must search across channels)
print(f'  Benchmarking delete_tweet (channel)...')
del_channel_times = []
for i in range(min(args.runs, len(channel_tweet_ids))):
    tid = channel_tweet_ids[i]
    del_api.clear_cache()
    ms, _ = measure_ms(lambda: del_api.delete_tweet(tid))
    del_channel_times.append(ms)

print(f'  Regular tweet delete: med={statistics.median(del_regular_times):.1f}ms')
print(f'  Channel tweet delete: med={statistics.median(del_channel_times):.1f}ms')

delete_results.append({
    'operation': 'delete_tweet (regular)',
    'parameter': f'{len(regular_tweet_ids)} tweets',
    'n': len(regular_tweet_ids),
    'cold_median_ms': round(statistics.median(del_regular_times), 1),
    'cold_mean_ms': round(statistics.mean(del_regular_times), 1),
    'warm_median_ms': 0,
    'warm_mean_ms': 0,
})
delete_results.append({
    'operation': 'delete_tweet (channel)',
    'parameter': f'{n_channels_del} channels x {n_tweets_per_channel} tweets',
    'n': len(channel_tweet_ids),
    'cold_median_ms': round(statistics.median(del_channel_times), 1),
    'cold_mean_ms': round(statistics.mean(del_channel_times), 1),
    'warm_median_ms': 0,
    'warm_mean_ms': 0,
})


# ============================================================
# Write combined CSV
# ============================================================
all_results = profile_results + trending_results + channel_results + delete_results

csv_path = os.path.join(args.output, 'results.csv')
with open(csv_path, 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=all_results[0].keys())
    writer.writeheader()
    writer.writerows(all_results)
print(f'\nCSV saved to {csv_path}')


# ============================================================
# Generate charts
# ============================================================
try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))

    # Chart 1: get_profile vs follower count
    ax = axes[0][0]
    if profile_results:
        x = [r['n'] for r in profile_results]
        cold = [r['cold_median_ms'] for r in profile_results]
        warm = [r['warm_median_ms'] for r in profile_results]
        ax.plot(x, cold, 'o-', label='Cold', color='#ef4444', linewidth=2)
        ax.plot(x, warm, 's-', label='Warm', color='#22c55e', linewidth=2)
        ax.set_xlabel('Follower Count')
        ax.set_ylabel('Latency (ms)')
        ax.set_title('get_profile Latency vs Followers')
        ax.legend()
        ax.grid(True, alpha=0.3)

    # Chart 2: get_trending vs tweet count
    ax = axes[0][1]
    if trending_results:
        x = [r['n'] for r in trending_results]
        cold = [r['cold_median_ms'] for r in trending_results]
        warm = [r['warm_median_ms'] for r in trending_results]
        ax.plot(x, cold, 'o-', label='Cold', color='#ef4444', linewidth=2)
        ax.plot(x, warm, 's-', label='Warm', color='#22c55e', linewidth=2)
        ax.set_xlabel('Total Tweets')
        ax.set_ylabel('Latency (ms)')
        ax.set_title('get_trending Latency vs Tweet Count')
        ax.legend()
        ax.grid(True, alpha=0.3)

    # Chart 3: get_channels vs channel count
    ax = axes[1][0]
    ch_list = [r for r in channel_results if r['operation'] == 'get_channels']
    if ch_list:
        x = [r['n'] for r in ch_list]
        cold = [r['cold_median_ms'] for r in ch_list]
        warm = [r['warm_median_ms'] for r in ch_list]
        ax.plot(x, cold, 'o-', label='Cold', color='#ef4444', linewidth=2)
        ax.plot(x, warm, 's-', label='Warm', color='#22c55e', linewidth=2)
        ax.set_xlabel('Channel Count')
        ax.set_ylabel('Latency (ms)')
        ax.set_title('get_channels Latency vs Channel Count')
        ax.legend()
        ax.grid(True, alpha=0.3)

    # Chart 4: delete_tweet comparison
    ax = axes[1][1]
    if delete_results:
        labels = [r['operation'].replace('delete_tweet ', '') for r in delete_results]
        times = [r['cold_median_ms'] for r in delete_results]
        colors = ['#3b82f6', '#f59e0b']
        bars = ax.bar(labels, times, color=colors[:len(labels)])
        ax.set_ylabel('Latency (ms)')
        ax.set_title('delete_tweet: Regular vs Channel')
        for bar, v in zip(bars, times):
            ax.text(bar.get_x() + bar.get_width()/2, v + 0.5,
                    f'{v:.1f}ms', ha='center', fontweight='bold')

    plt.tight_layout()
    path = os.path.join(args.output, 'graph_ops_benchmark.png')
    plt.savefig(path, dpi=150)
    plt.close()
    print(f'Chart saved: {path}')

except ImportError:
    print('matplotlib not installed — CSV saved, skipping charts')
