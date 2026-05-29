"""Selective workload benchmark for topology index.

Creates a user with high fan-out but low selectivity:
  - N follows (Follow edges -> Profile nodes)  = noise
  - M tweets  (Post edges -> Tweet nodes)       = targets

Compares INDEX ON vs INDEX OFF on the same server by toggling
JAC_INDEX_ENABLED via the bench_feed walker's index_enabled param.

Usage:
    python bench_selective.py -u http://localhost:8888 --follows 100 --tweets 5 -r 5
"""

from core import parser, LittleXAPI, NS_TO_MS
import json
import statistics

parser.description = 'Selective workload: INDEX ON vs OFF on same server'
parser.add_argument('--follows', default=100, type=int,
                    help='Number of users to follow (noise edges)')
parser.add_argument('--tweets', default=5, type=int,
                    help='Number of tweets to create (target edges)')
parser.add_argument('-r', '--runs', default=5, type=int,
                    help='Number of timed runs per mode')
args = parser.parse_args()

api = LittleXAPI(args.url)
PASSWORD = 'testte'

total_edges = args.follows + args.tweets
selectivity = args.tweets / total_edges * 100

print(f'Selective workload: {args.follows} follows + {args.tweets} tweets '
      f'(fan-out={total_edges}, selectivity={selectivity:.1f}%)')
print()

# Create followee users
print(f'Creating {args.follows} followee users...')
followee_ids = []
for i in range(args.follows):
    uid = api.create_user(f'followee_{i}@bench.com', PASSWORD, f'Followee_{i}')
    followee_ids.append(uid)
    if (i + 1) % 50 == 0:
        print(f'  Created {i+1}/{args.follows}')

# Create the benchmark user
print('Creating benchmark user...')
bench_uid = api.create_user('bench_user@bench.com', PASSWORD, 'BenchUser')

# Create tweets
for i in range(args.tweets):
    api.create_tweet(f'Benchmark tweet {i}')

# Follow all users
print(f'Following {args.follows} users...')
for uid in followee_ids:
    api.follow_user(uid)

print(f'Setup complete.\n')

def call_bench(clear, index_enabled):
    r = api.session.post('/walker/bench_feed', data=json.dumps({
        'clear_before': clear,
        'index_enabled': index_enabled
    }))
    return r.json()['data']['reports'][0]

def run_mode(label, index_enabled, runs):
    # Warm up
    call_bench(False, index_enabled)
    print(f'=== {label} WARM ({runs} runs) ===')
    warm = []
    for i in range(runs):
        r = call_bench(False, index_enabled)
        warm.append(r['ms_total_traversal'])
        print(f'  Run {i+1}: {r["ms_total_traversal"]:.3f}ms  '
              f'(tweets={r["tweet_count"]}, l1={r["l1_after"]})')

    print(f'=== {label} COLD ({runs} runs) ===')
    cold = []
    for i in range(runs):
        r = call_bench(True, index_enabled)
        cold.append(r['ms_total_traversal'])
        print(f'  Run {i+1}: {r["ms_total_traversal"]:.3f}ms  '
              f'(tweets={r["tweet_count"]}, l1={r["l1_after"]})')
    print()
    return warm, cold

off_warm, off_cold = run_mode('INDEX OFF', 'false', args.runs)
on_warm, on_cold = run_mode('INDEX ON', 'true', args.runs)

print('=' * 60)
print(f'RESULTS (fan-out={total_edges}, selectivity={selectivity:.1f}%)')
print('=' * 60)

def s(times):
    return f'mean={statistics.mean(times):.3f}ms  med={statistics.median(times):.3f}ms  min={min(times):.3f}ms'

print(f'OFF warm:  {s(off_warm)}')
print(f'OFF cold:  {s(off_cold)}')
print(f'ON  warm:  {s(on_warm)}')
print(f'ON  cold:  {s(on_cold)}')

off_cold_med = statistics.median(off_cold)
on_cold_med = statistics.median(on_cold)
if on_cold_med > 0:
    ratio = off_cold_med / on_cold_med
    print(f'\nCold start: INDEX ON is {ratio:.2f}x vs OFF')
