"""Filter pushdown benchmark for Jac graph backend.

Tests attribute-filtered queries that benefit from pushing filters
to the database (MongoDB) instead of loading all nodes and filtering in Python.

Scenarios:
  1. like_tweet at scale — find_tweet does [allroots()-->(?:Profile)-->(?:Tweet, jac_id == X)]
  2. follow_user at scale — [allroots()-->(?:Profile, jac_id == X)]
  3. delete_tweet at scale — [profile-->(?:Tweet, jac_id == X)] with many tweets

Usage:
    python bench_filter_pushdown.py -u http://localhost:8080 -r 10
"""

from core import parser, LittleXAPI
import json
import statistics
import csv
import os
import time

parser.description = 'Filter pushdown benchmark (Jac graph)'
parser.add_argument('-r', '--runs', default=10, type=int,
                    help='Timed runs per scenario')
parser.add_argument('--output', default='filter_pushdown_results',
                    help='Output directory')
parser.add_argument('--user-counts', default='50,200,500',
                    help='Number of users in the system for global lookups')
parser.add_argument('--tweet-counts', default='50,200,500',
                    help='Number of tweets per user for targeted lookups')
args = parser.parse_args()

PASSWORD = 'testte'
os.makedirs(args.output, exist_ok=True)

api = LittleXAPI(args.url)


def measure_ms(fn):
    start = time.perf_counter()
    result = fn()
    return (time.perf_counter() - start) * 1000, result


# ============================================================
# 1. follow_user at scale — global profile lookup by ID
#    Query: [allroots()-->(?:Profile, jac_id == target_id)]
# ============================================================
print('=' * 60)
print('1. FOLLOW_USER — global profile lookup by jac_id')
print('   Query: [allroots()-->(?:Profile, jac_id == X)]')
print('=' * 60)

user_counts = [int(x) for x in args.user_counts.split(',')]
follow_results = []

for n_users in user_counts:
    print(f'\n  Creating {n_users} users...')
    user_ids = []
    for i in range(n_users):
        uid = api.create_user(f'fp_follow_{n_users}_{i}@b.com', PASSWORD, f'FP_F_{n_users}_{i}')
        user_ids.append(uid)
        if (i + 1) % 100 == 0:
            print(f'    {i+1}/{n_users}')

    # Create a bench user who will follow others
    bench_api = LittleXAPI(args.url)
    bench_api.create_user(f'fp_bench_follow_{n_users}@b.com', PASSWORD, f'FPBenchFollow_{n_users}')

    # Warm up
    bench_api.follow_user(user_ids[0])

    # Time follow_user for targets at different positions
    times = []
    for i in range(min(args.runs, len(user_ids) - 1)):
        target = user_ids[i + 1]  # skip the one we already followed
        ms, _ = measure_ms(lambda: bench_api.follow_user(target))
        times.append(ms)

    med = statistics.median(times)
    print(f'  follow_user ({n_users} users): med={med:.1f}ms  mean={statistics.mean(times):.1f}ms')

    follow_results.append({
        'operation': 'follow_user',
        'scale': f'{n_users} users',
        'n': n_users,
        'median_ms': round(med, 1),
        'mean_ms': round(statistics.mean(times), 1),
        'min_ms': round(min(times), 1),
        'max_ms': round(max(times), 1),
    })


# ============================================================
# 2. like_tweet at scale — global tweet lookup by jac_id
#    Query: [allroots()-->(?:Profile)-->(?:Tweet, jac_id == X)]
# ============================================================
print('\n' + '=' * 60)
print('2. LIKE_TWEET — global tweet lookup by jac_id')
print('   Query: [allroots()-->(?:Profile)-->(?:Tweet, jac_id == X)]')
print('=' * 60)

like_results = []

# Reuse existing users, create tweets, then like them from a different user
for n_users in user_counts:
    print(f'\n  Setting up {n_users} users with tweets...')

    # Create users with 5 tweets each
    tweet_ids_all = []
    for i in range(n_users):
        like_api = LittleXAPI(args.url)
        like_api.create_user(f'fp_like_{n_users}_{i}@b.com', PASSWORD, f'FP_L_{n_users}_{i}')
        for t in range(5):
            tid = like_api.create_tweet(f'Like test {n_users}_{i}_{t}')
            tweet_ids_all.append(tid)
        if (i + 1) % 100 == 0:
            print(f'    {i+1}/{n_users}')

    total_tweets = len(tweet_ids_all)
    print(f'  {total_tweets} tweets across {n_users} users.')

    # Create liker user
    liker_api = LittleXAPI(args.url)
    liker_api.create_user(f'fp_liker_{n_users}@b.com', PASSWORD, f'FPLiker_{n_users}')

    # Warm up
    liker_api.like_tweet(tweet_ids_all[0])

    # Time like_tweet for random tweets
    times = []
    for i in range(min(args.runs, len(tweet_ids_all) - 1)):
        tid = tweet_ids_all[i + 1]
        ms, _ = measure_ms(lambda: liker_api.like_tweet(tid))
        times.append(ms)

    med = statistics.median(times)
    print(f'  like_tweet ({n_users} users, {total_tweets} tweets): med={med:.1f}ms  mean={statistics.mean(times):.1f}ms')

    like_results.append({
        'operation': 'like_tweet',
        'scale': f'{n_users} users ({total_tweets} tweets)',
        'n': total_tweets,
        'median_ms': round(med, 1),
        'mean_ms': round(statistics.mean(times), 1),
        'min_ms': round(min(times), 1),
        'max_ms': round(max(times), 1),
    })


# ============================================================
# 3. delete_tweet at scale — targeted lookup within user's tweets
#    Query: [profile-->(?:Tweet, jac_id == X)]
# ============================================================
print('\n' + '=' * 60)
print('3. DELETE_TWEET — targeted tweet lookup by jac_id')
print('   Query: [profile-->(?:Tweet, jac_id == X)]')
print('=' * 60)

tweet_counts = [int(x) for x in args.tweet_counts.split(',')]
delete_results = []

for n_tweets in tweet_counts:
    print(f'\n  Creating user with {n_tweets} tweets...')
    del_api = LittleXAPI(args.url)
    del_api.create_user(f'fp_del_{n_tweets}@b.com', PASSWORD, f'FPDel_{n_tweets}')

    tweet_ids = []
    for i in range(n_tweets):
        tid = del_api.create_tweet(f'Delete test {n_tweets}_{i}')
        tweet_ids.append(tid)
        if (i + 1) % 100 == 0:
            print(f'    {i+1}/{n_tweets}')

    # Time delete_tweet
    times = []
    for i in range(min(args.runs, len(tweet_ids))):
        tid = tweet_ids[i]
        ms, _ = measure_ms(lambda: del_api.delete_tweet(tid))
        times.append(ms)

    med = statistics.median(times)
    print(f'  delete_tweet ({n_tweets} tweets): med={med:.1f}ms  mean={statistics.mean(times):.1f}ms')

    delete_results.append({
        'operation': 'delete_tweet',
        'scale': f'{n_tweets} tweets',
        'n': n_tweets,
        'median_ms': round(med, 1),
        'mean_ms': round(statistics.mean(times), 1),
        'min_ms': round(min(times), 1),
        'max_ms': round(max(times), 1),
    })


# ============================================================
# Write CSV
# ============================================================
all_results = follow_results + like_results + delete_results

csv_path = os.path.join(args.output, 'results.csv')
with open(csv_path, 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=all_results[0].keys())
    writer.writeheader()
    writer.writerows(all_results)
print(f'\nCSV saved to {csv_path}')

# ============================================================
# Generate chart
# ============================================================
try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 3, figsize=(18, 5))

    for ax, data, title in [
        (axes[0], follow_results, 'follow_user\n(global profile lookup)'),
        (axes[1], like_results, 'like_tweet\n(global tweet lookup)'),
        (axes[2], delete_results, 'delete_tweet\n(targeted tweet lookup)'),
    ]:
        x = [r['n'] for r in data]
        y = [r['median_ms'] for r in data]
        ax.plot(x, y, 'o-', color='#3b82f6', linewidth=2, markersize=8)
        ax.set_xlabel('Scale (items)')
        ax.set_ylabel('Median Latency (ms)')
        ax.set_title(title)
        ax.grid(True, alpha=0.3)
        for xi, yi in zip(x, y):
            ax.annotate(f'{yi:.1f}ms', (xi, yi), textcoords="offset points",
                       xytext=(0, 10), ha='center', fontsize=9)

    plt.tight_layout()
    path = os.path.join(args.output, 'filter_pushdown.png')
    plt.savefig(path, dpi=150)
    plt.close()
    print(f'Chart saved: {path}')

except ImportError:
    print('matplotlib not installed — CSV saved, skipping charts')
