#!/usr/bin/env python3
"""Run the full Jac graph benchmark suite against a running backend.

Usage:
    # Naive SAM (main branch):
    python run_all.py -u http://192.168.49.2:30080 --tag Naive_SAM_v2

    # Filter Pushdown branch:
    python run_all.py -u http://192.168.49.2:30080 --tag Filter_Pushdown_v2

Each script is run in the benchmark directory so that 'from core import ...'
resolves to the local core.py. Results land in <tag>/<script_output_dir>/.
The DB is NOT cleared between scripts — each script manages its own setup
and teardown internally. (clear_data is called per-script as needed.)
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).parent


def restart_jaseci_pod(url: str):
    """Bounce the jaseci app pod to clear in-memory `allroots()` state.

    After many user-creation operations, allroots() starts returning stale
    results — cross-root follow_user calls then fail with 'User not found'.
    Restarting the pod resets the in-memory state. MongoDB / Redis state
    persists (different pods), so bench data carries across, but the bench
    scripts use unique per-script naming so collisions don't happen.
    """
    print('  Restarting jaseci pod to reset allroots() state...')
    subprocess.run(['kubectl', 'delete', 'pod', '-n', 'default', '-l', 'app=jaseci',
                    '--field-selector=status.phase=Running',
                    '--ignore-not-found'],
                   check=False, capture_output=True)
    # wait for new pod to be ready
    subprocess.run(['kubectl', 'wait', 'pod', '-n', 'default', '-l', 'app=jaseci',
                    '--for=condition=Ready', '--timeout=120s'],
                   check=False, capture_output=True)
    # port-forward dies when the pod restarts — bring it back
    # kill any stale forwarders first
    subprocess.run(['pkill', '-f', 'kubectl port-forward.*jaseci-service'],
                   check=False, capture_output=True)
    time.sleep(1)
    subprocess.Popen(['kubectl', 'port-forward', 'svc/jaseci-service',
                      '8080:8000', '-n', 'default'],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # wait for the API to come back
    for _ in range(30):
        try:
            r = requests.get(url.rstrip('/') + '/docs', timeout=2)
            if r.status_code == 200:
                print('  pod ready')
                return
        except Exception:
            pass
        time.sleep(2)
    print('  WARNING: API did not come back within 60s')

parser = argparse.ArgumentParser(description='Run full Jac graph benchmark suite')
parser.add_argument('-u', '--url', default='http://192.168.49.2:30080',
                    help='Base URL of the Jac backend (default: minikube NodePort)')
parser.add_argument('--tag', default='results',
                    help='Top-level output directory name (e.g. Naive_SAM_v2)')
# Per-script run counts — keep conservative to match previous Naive_SAM runs
# so old and new results stay comparable. Increase with --runs-eval etc. if needed.
parser.add_argument('--runs-eval',        default=5,   type=int)
parser.add_argument('--runs-archetypes',  default=3,   type=int)
parser.add_argument('--runs-write-read',  default=5,   type=int)
parser.add_argument('--runs-graph-ops',   default=5,   type=int)
parser.add_argument('--runs-search',      default=5,   type=int)
parser.add_argument('--runs-cache',       default=5,   type=int)
parser.add_argument('--runs-fp',          default=3,   type=int)
parser.add_argument('--archetype-scales', default='0.1,0.5',
                    help='Scale factors for archetype bench (default: 0.1,0.5)')
parser.add_argument('--skip', default='',
                    help='Comma-separated script names to skip (e.g. bench_cache)')
args = parser.parse_args()

OUT = HERE / args.tag
OUT.mkdir(exist_ok=True)
skip = {s.strip() for s in args.skip.split(',') if s.strip()}

URL = args.url

SCRIPTS = [
    {
        'name': 'bench_evaluation',
        'script': 'bench_evaluation.py',
        'extra': ['-r', str(args.runs_eval), '--output', str(OUT / 'eval_results')],
    },
    {
        'name': 'bench_archetypes',
        'script': 'bench_archetypes.py',
        'extra': ['-r', str(args.runs_archetypes),
                  '--scales', args.archetype_scales,
                  '--output', str(OUT / 'archetype_results')],
    },
    {
        'name': 'bench_concurrent',
        'script': 'bench_concurrent.py',
        'extra': ['--users', '20', '--requests', '50',
                  '--concurrency-levels', '1,5,10,20',
                  '--output', str(OUT / 'concurrent_results')],
    },
    {
        'name': 'bench_write_read',
        'script': 'bench_write_read.py',
        'extra': ['-r', str(args.runs_write_read),
                  '--output', str(OUT / 'write_read_results')],
    },
    {
        'name': 'bench_graph_ops',
        'script': 'bench_graph_ops.py',
        'extra': ['-r', str(args.runs_graph_ops),
                  '--follower-counts', '50,200,500',
                  '--tweet-counts', '100,500,1000',
                  '--channel-counts', '10,50',
                  '--output', str(OUT / 'graph_ops_results')],
    },
    {
        'name': 'bench_search',
        'script': 'bench_search.py',
        'extra': ['-r', str(args.runs_search),
                  '--tweets', '300', '--follows', '30',
                  '--output', str(OUT / 'search_results')],
    },
    {
        'name': 'bench_cache',
        'script': 'bench_cache.py',
        'extra': ['-r', str(args.runs_cache),
                  '--output', str(OUT / 'cache_results')],
    },
    {
        'name': 'bench_filter_pushdown',
        'script': 'bench_filter_pushdown.py',
        'extra': ['-r', str(args.runs_fp),
                  '--output', str(OUT / 'filter_pushdown_results')],
    },
]


def run_script(script_name, script, extra_args):
    """Run a single benchmark script as a subprocess and return success."""
    cmd = [sys.executable, str(HERE / script), '-u', URL] + extra_args
    print(f'\n{"="*60}')
    print(f'Running: {script_name}')
    print(f'Command: {" ".join(cmd)}')
    print(f'{"="*60}')
    t0 = time.time()
    result = subprocess.run(cmd, cwd=str(HERE), check=False)
    elapsed = time.time() - t0
    msg = 'OK' if result.returncode == 0 else f'FAILED (exit {result.returncode})'
    print(f'\n{script_name}: {msg} in {elapsed:.0f}s')
    return result.returncode == 0


summary = []
for s in SCRIPTS:
    if s['name'] in skip:
        print(f'\nSkipping {s["name"]} (--skip)')
        summary.append((s['name'], 'skipped'))
        continue
    print(f'\n>> Restarting jaseci pod before {s["name"]}')
    restart_jaseci_pod(URL)
    ok = run_script(s['name'], s['script'], s['extra'])
    summary.append((s['name'], 'OK' if ok else 'FAILED'))

print(f'\n{"="*60}')
print(f'SUMMARY  (tag: {args.tag})')
print(f'{"="*60}')
for name, status in summary:
    print(f'  {status:8s}  {name}')
print(f'\nResults in: {OUT}')
