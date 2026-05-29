"""User archetype benchmark — different graph shapes reveal index strengths/weaknesses.

Sweeps across multiple scale factors for each archetype to show how
performance changes as graphs grow.

Usage:
    python bench_archetypes.py -u http://localhost:8080 -r 5
    python bench_archetypes.py -u http://localhost:8080 -r 5 --scales 0.1,0.5,1.0
"""

from core import parser, LittleXAPI
import json
import statistics
import csv
import os
import time

parser.description = 'User archetype benchmark: different graph shapes at varying scales'
parser.add_argument('-r', '--runs', default=5, type=int,
                    help='Timed runs per archetype per mode')
parser.add_argument('--output', default='archetype_results',
                    help='Output directory for CSV and charts')
parser.add_argument('--scales', default='0.1,0.5,1.0',
                    help='Comma-separated scale factors (default: 0.1,0.5,1.0)')
args = parser.parse_args()

api = LittleXAPI(args.url)
PASSWORD = 'testte'
os.makedirs(args.output, exist_ok=True)

scales = [float(x) for x in args.scales.split(',')]

# Base archetype definitions (at scale=1.0)
BASE_ARCHETYPES = [
    {'name': 'Lurker',       'follows': 500, 'tweets': 0,    'channels': 0},
    {'name': 'Celebrity',    'follows': 20,  'tweets': 500,  'channels': 0},
    {'name': 'Power User',   'follows': 300, 'tweets': 200,  'channels': 10},
    {'name': 'Bot/Spammer',  'follows': 1000,'tweets': 500,  'channels': 0},
    {'name': 'Channel Admin','follows': 50,  'tweets': 100,  'channels': 50},
]

user_counter = [0]  # mutable counter for unique emails


def setup_archetype(arch, follows, tweets, channels):
    idx = user_counter[0]
    user_counter[0] += 1

    followee_ids = []
    if follows > 0:
        print(f'    Creating {follows} followee users...')
        for i in range(follows):
            uid = api.create_user(
                f'a{idx}_f{i}@b.com', PASSWORD, f'F{idx}_{i}', 'f'
            )
            for t in range(3):
                api.create_tweet(f'F{idx}_{i} t{t}')
            followee_ids.append(uid)
            if (i + 1) % 100 == 0:
                print(f'      {i+1}/{follows}')

    email = f'arch_{idx}@b.com'
    api.create_user(email, PASSWORD, f'{arch["name"]}_{idx}')

    if tweets > 0:
        for i in range(tweets):
            api.create_tweet(f'{arch["name"]} tweet #{i}')

    if channels > 0:
        for i in range(channels):
            api.session.post('/walker/create_channel', data=json.dumps({
                'name': f'a{idx}_ch{i}', 'description': 'bench'
            }))

    if followee_ids:
        print(f'    Following {len(followee_ids)} users...')
        for uid in followee_ids:
            api.follow_user(uid)

    return email


def cold_run(index_enabled):
    """Run one cold bench_feed iteration and time it from the CLIENT side.

    Historically this returned only the walker's in-server `ms_total_traversal`
    value, which excluded the HTTP round-trip and JSON-encode cost that the
    Neo4j and SQLAlchemy harnesses pay in their own timings. That was the
    dominant source of Jac-favouring measurement bias on small workloads —
    so we now wrap the HTTP call in `perf_counter` and override
    `ms_total_traversal` with the end-to-end client latency before returning.
    The walker still reports L1 sizes, which we keep for the memory-reduction
    columns.

    `bench_feed` was also updated (server.jac) to build full tweet dict
    records and sort by created_at DESC, so the work it does now matches the
    production `load_feed` walker — closing the ID-only / no-sort bias that
    made the previous cross-backend comparison unfair.
    """
    api.clear_cache()
    t0 = time.perf_counter()
    r = api.bench_feed(clear_before=False, index_enabled=index_enabled)
    client_ms = (time.perf_counter() - t0) * 1000
    r['ms_total_traversal'] = client_ms
    r['client_ms'] = client_ms
    return r


results = []

print(f'Archetype benchmark: {len(BASE_ARCHETYPES)} archetypes x {len(scales)} scales, {args.runs} runs each')
print(f'Scales: {scales}')
print()

for arch in BASE_ARCHETYPES:
    for scale in scales:
        follows = int(arch['follows'] * scale)
        tweets = int(arch['tweets'] * scale)
        channels = int(arch['channels'] * scale)
        total_edges = follows + tweets + channels
        selectivity = (tweets / total_edges * 100) if total_edges > 0 else 0

        print(f'[{arch["name"]} @ {scale}x] follows={follows}, tweets={tweets}, '
              f'channels={channels} (selectivity={selectivity:.1f}%)')

        setup_archetype(arch, follows, tweets, channels)

        # Warm up
        cold_run('false')

        # INDEX OFF cold
        off_times = []
        off_l1 = 0
        for i in range(args.runs):
            r = cold_run('false')
            off_times.append(r['ms_total_traversal'])
            off_l1 = r['l1_after']

        # INDEX ON cold
        on_times = []
        on_l1 = 0
        for i in range(args.runs):
            r = cold_run('true')
            on_times.append(r['ms_total_traversal'])
            on_l1 = r['l1_after']

        off_med = statistics.median(off_times)
        on_med = statistics.median(on_times)
        speedup = off_med / on_med if on_med > 0 else float('inf')

        print(f'  OFF={off_med:.1f}ms  ON={on_med:.1f}ms  Speedup={speedup:.1f}x  '
              f'L1: {off_l1}->{on_l1}')
        print()

        results.append({
            'archetype': arch['name'],
            'scale': scale,
            'follows': follows,
            'tweets': tweets,
            'channels': channels,
            'total_edges': total_edges,
            'selectivity_pct': round(selectivity, 1),
            'off_median_ms': round(off_med, 3),
            'on_median_ms': round(on_med, 3),
            'speedup': round(speedup, 2),
            'off_l1': off_l1,
            'on_l1': on_l1,
        })

# Write CSV
csv_path = os.path.join(args.output, 'results.csv')
with open(csv_path, 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=results[0].keys())
    writer.writeheader()
    writer.writerows(results)
print(f'CSV saved to {csv_path}')

# Generate charts
try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np

    archetype_names = list(dict.fromkeys(r['archetype'] for r in results))
    n_archetypes = len(archetype_names)
    n_scales = len(scales)

    # Chart 1: Grouped bar — speedup by archetype and scale
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

    x = np.arange(n_archetypes)
    width = 0.8 / n_scales

    for i, scale in enumerate(scales):
        speedups = [r['speedup'] for r in results if r['scale'] == scale]
        offset = (i - n_scales / 2 + 0.5) * width
        bars = ax1.bar(x + offset, speedups, width, label=f'{scale}x scale')
        for bar, v in zip(bars, speedups):
            ax1.text(bar.get_x() + bar.get_width()/2, v + 0.1,
                    f'{v:.1f}', ha='center', fontsize=7)

    ax1.set_xticks(x)
    ax1.set_xticklabels(archetype_names, rotation=20, ha='right')
    ax1.set_ylabel('Speedup (x)')
    ax1.set_title('Index Speedup by Archetype and Scale')
    ax1.legend()
    ax1.axhline(y=1.0, color='black', linestyle='--', alpha=0.3)

    # Chart 2: L1 memory reduction by archetype and scale
    for i, scale in enumerate(scales):
        off_l1s = [r['off_l1'] for r in results if r['scale'] == scale]
        on_l1s = [r['on_l1'] for r in results if r['scale'] == scale]
        reductions = [round((1 - on/off) * 100, 1) if off > 0 else 0
                     for off, on in zip(off_l1s, on_l1s)]
        offset = (i - n_scales / 2 + 0.5) * width
        ax2.bar(x + offset, reductions, width, label=f'{scale}x scale')

    ax2.set_xticks(x)
    ax2.set_xticklabels(archetype_names, rotation=20, ha='right')
    ax2.set_ylabel('L1 Memory Reduction (%)')
    ax2.set_title('Memory Saved by Index (Archetype x Scale)')
    ax2.legend()

    plt.tight_layout()
    path = os.path.join(args.output, 'archetype_sweep.png')
    plt.savefig(path, dpi=150)
    plt.close()
    print(f'Chart saved: {path}')

    # Chart 3: Latency scaling — how each archetype's latency grows with scale
    fig, axes = plt.subplots(1, n_archetypes, figsize=(4 * n_archetypes, 5), sharey=True)
    if n_archetypes == 1:
        axes = [axes]

    for i, name in enumerate(archetype_names):
        ax = axes[i]
        arch_data = [r for r in results if r['archetype'] == name]
        s = [r['scale'] for r in arch_data]
        off = [r['off_median_ms'] for r in arch_data]
        on = [r['on_median_ms'] for r in arch_data]

        ax.plot(s, off, 'o-', label='INDEX OFF', color='#ef4444', linewidth=2)
        ax.plot(s, on, 's-', label='INDEX ON', color='#22c55e', linewidth=2)
        ax.set_xlabel('Scale Factor')
        ax.set_title(name)
        ax.legend(fontsize=7)
        ax.grid(True, alpha=0.3)

    axes[0].set_ylabel('Cold Start Latency (ms)')
    fig.suptitle('Latency Scaling by Archetype', fontsize=14)
    plt.tight_layout()
    path = os.path.join(args.output, 'archetype_scaling.png')
    plt.savefig(path, dpi=150)
    plt.close()
    print(f'Chart saved: {path}')

except ImportError:
    print('matplotlib not installed — CSV saved, skipping charts')
