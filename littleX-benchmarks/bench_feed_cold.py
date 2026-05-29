"""Cold-start vs warm-cache benchmark for load_feed.

Measures the performance difference when filtering connected nodes
(Profile -> Tweet, Profile -> Follow -> Profile -> Tweet) with:
  - WARM: caches (SAM topology index + L1 memory) already populated
  - COLD: caches cleared before each run via /walker/clear_cache

Usage:
    # First import data, then run benchmark
    python import_data.py -u http://localhost:8000 -i little_x_dataset.json -n 100
    python bench_feed_cold.py -u http://localhost:8000 -r 10

    # With a specific user (must already exist and be logged in)
    python bench_feed_cold.py -u http://localhost:8000 -r 10 --email viewer@viewer.net
"""

from core import parser, LittleXAPI, NS_TO_MS
import time
import statistics

parser.description = 'Cold-start vs warm-cache benchmark for load_feed'
parser.add_argument('-r', '--runs', default=5, type=int,
                    help='Number of timed runs per mode (default: 5)')
parser.add_argument('--email', default='viewer@viewer.net',
                    help='Email of the user to benchmark (default: viewer@viewer.net)')
parser.add_argument('--password', default='testte',
                    help='Password for the user (default: testte)')
parser.add_argument('--search-query', default='',
                    help='Optional search query to pass to load_feed')
args = parser.parse_args()

api = LittleXAPI(args.url)

# Authenticate as the benchmark user
print(f'Authenticating as {args.email}...')
api.authenticate_user(args.email, args.password)

# --- Warm-up run (populate caches) ---
print('Warm-up run...')
api.load_feed()

# --- WARM cache runs ---
print(f'\n=== WARM CACHE ({args.runs} runs) ===')
warm_times = []
for i in range(args.runs):
    t0 = time.time_ns()
    r = api.load_feed()
    elapsed_ms = (time.time_ns() - t0) / NS_TO_MS
    tweet_count = len(r.json().get('data', {}).get('reports', [[]]))
    warm_times.append(elapsed_ms)
    print(f'  Run {i+1}: {elapsed_ms:.2f} ms')

# --- COLD cache runs ---
print(f'\n=== COLD START ({args.runs} runs) ===')
cold_times = []
for i in range(args.runs):
    # Clear all caches before each run
    api.clear_cache()
    t0 = time.time_ns()
    r = api.load_feed()
    elapsed_ms = (time.time_ns() - t0) / NS_TO_MS
    cold_times.append(elapsed_ms)
    print(f'  Run {i+1}: {elapsed_ms:.2f} ms (cache cleared before)')

# --- Results ---
print('\n' + '=' * 50)
print('RESULTS')
print('=' * 50)

def summarize(label, times):
    avg = statistics.mean(times)
    med = statistics.median(times)
    mn = min(times)
    mx = max(times)
    std = statistics.stdev(times) if len(times) > 1 else 0.0
    print(f'{label}:')
    print(f'  Mean:   {avg:.2f} ms')
    print(f'  Median: {med:.2f} ms')
    print(f'  Min:    {mn:.2f} ms')
    print(f'  Max:    {mx:.2f} ms')
    print(f'  StdDev: {std:.2f} ms')
    return avg

warm_avg = summarize('WARM (cached)', warm_times)
cold_avg = summarize('COLD (no cache)', cold_times)

if warm_avg > 0:
    overhead = ((cold_avg - warm_avg) / warm_avg) * 100
    speedup = cold_avg / warm_avg if warm_avg > 0 else float('inf')
    print(f'\nCold-start overhead: {overhead:.1f}%')
    print(f'Warm speedup factor: {speedup:.2f}x')
else:
    print('\nWarm average is 0 ms, cannot compute speedup.')
