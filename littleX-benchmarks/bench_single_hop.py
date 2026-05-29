"""Single-hop selective benchmark using existing bench_feed walker.

Creates a user with high fan-out but low selectivity:
  - N follows (Follow edges -> Profile nodes)  = noise neighbors
  - M tweets  (Post edges -> Tweet nodes)       = target neighbors

Uses bench_feed walker which reports per-phase timing:
  ms_my_tweets = time for [profile-->(?:Tweet)] (the selective single-hop query)
  ms_follow_tweets = time for multi-hop Follow->Profile->Tweet

We focus on ms_my_tweets to isolate the topology index benefit:
  INDEX OFF: iterates ALL N+M edges, loads ALL neighbors, filters by type
  INDEX ON:  SAM resolves M tweet IDs, bulk_get fetches only M nodes

Usage:
    python bench_single_hop.py -u http://localhost:8080 --follows 200 --tweets 5 -r 5
"""

from core import parser, LittleXAPI
import json
import statistics

parser.description = 'Single-hop selective: INDEX ON vs OFF via bench_feed'
parser.add_argument('--follows', default=100, type=int,
                    help='Number of Follow edges (noise)')
parser.add_argument('--tweets', default=5, type=int,
                    help='Number of Post->Tweet edges (targets)')
parser.add_argument('-r', '--runs', default=5, type=int,
                    help='Timed runs per mode')
args = parser.parse_args()

api = LittleXAPI(args.url)
PASSWORD = 'testte'

total = args.follows + args.tweets
selectivity = args.tweets / total * 100

print(f'Single-hop benchmark: {args.follows} follows + {args.tweets} tweets')
print(f'Fan-out={total}, selectivity={selectivity:.1f}%')
print()

# Setup
print(f'Creating {args.follows} followee users...')
followee_ids = []
for i in range(args.follows):
    uid = api.create_user(f'sh_followee_{i}@bench.com', PASSWORD, f'SH_Followee_{i}')
    followee_ids.append(uid)
    if (i + 1) % 50 == 0:
        print(f'  {i+1}/{args.follows}')

print('Creating benchmark user + tweets...')
api.create_user('sh_bench@bench.com', PASSWORD, 'SH_Bench')
for i in range(args.tweets):
    api.create_tweet(f'SH tweet {i}')

print(f'Following {args.follows} users...')
for uid in followee_ids:
    api.follow_user(uid)
print('Setup complete.\n')

def call(clear, index):
    r = api.session.post('/walker/bench_feed', data=json.dumps({
        'clear_before': clear,
        'index_enabled': index
    }))
    return r.json()['data']['reports'][0]

def run_mode(label, index, runs):
    # Warm up
    call(False, index)
    print(f'--- {label} WARM ({runs} runs) ---')
    warm_single = []
    warm_total = []
    for i in range(runs):
        r = call(False, index)
        warm_single.append(r['ms_my_tweets'])
        warm_total.append(r['ms_total_traversal'])
        print(f'  my_tweets={r["ms_my_tweets"]:.3f}ms  '
              f'follow_tweets={r["ms_follow_tweets"]:.3f}ms  '
              f'total={r["ms_total_traversal"]:.3f}ms  '
              f'l1={r["l1_after"]}')

    print(f'--- {label} COLD ({runs} runs) ---')
    cold_single = []
    cold_total = []
    for i in range(runs):
        r = call(True, index)
        cold_single.append(r['ms_my_tweets'])
        cold_total.append(r['ms_total_traversal'])
        print(f'  my_tweets={r["ms_my_tweets"]:.3f}ms  '
              f'follow_tweets={r["ms_follow_tweets"]:.3f}ms  '
              f'total={r["ms_total_traversal"]:.3f}ms  '
              f'l1={r["l1_after"]}')
    print()
    return warm_single, cold_single, warm_total, cold_total

off_ws, off_cs, off_wt, off_ct = run_mode('INDEX OFF', 'false', args.runs)
on_ws, on_cs, on_wt, on_ct = run_mode('INDEX ON', 'true', args.runs)

print('=' * 70)
print(f'RESULTS (fan-out={total}, selectivity={selectivity:.1f}%)')
print('=' * 70)

def s(t):
    return f'mean={statistics.mean(t):.3f}ms  med={statistics.median(t):.3f}ms  min={min(t):.3f}ms'

print(f'\n[profile-->(?:Tweet)] — single-hop selective query:')
print(f'  OFF warm:  {s(off_ws)}')
print(f'  OFF cold:  {s(off_cs)}')
print(f'  ON  warm:  {s(on_ws)}')
print(f'  ON  cold:  {s(on_cs)}')

print(f'\nFull traversal (profile + follow + tweets):')
print(f'  OFF warm:  {s(off_wt)}')
print(f'  OFF cold:  {s(off_ct)}')
print(f'  ON  warm:  {s(on_wt)}')
print(f'  ON  cold:  {s(on_ct)}')

off_med = statistics.median(off_cs)
on_med = statistics.median(on_cs)
if on_med > 0 and off_med > 0:
    print(f'\nSingle-hop cold: OFF={off_med:.3f}ms  ON={on_med:.3f}ms  '
          f'Speedup={off_med/on_med:.2f}x')
