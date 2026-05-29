"""Concurrent load benchmark for Neo4j (database baseline).

One-to-one port of bench_concurrent.py from the SQLAlchemy and Jac suites.

Spins up N users, each with 5 tweets and a follow ring (each user follows
the next 5), then dispatches load_feed() / create_tweet() requests through
a ThreadPoolExecutor at varying concurrency levels in two modes:

  - read-only: 100% load_feed
  - mixed-80/20: 80% load_feed + 20% create_tweet

Reports throughput, p50/p95/p99 latency, and error counts per concurrency
level. This is the scenario where the graph database itself (its lock
manager, page cache contention, and bolt server thread pool) is on trial.

CSV columns are byte-compatible with the SQLAlchemy/Jac versions:
    mode, concurrency, throughput_rps, p50_ms, p95_ms, p99_ms,
    mean_ms, min_ms, max_ms, errors

The Neo4j Python driver is thread-safe and a single GraphDatabase.driver
manages an internal connection pool — the threads share that driver and
each opens its own short-lived session, which is the canonical pattern
for concurrent workloads in Neo4j.

Usage:
    python neo4j_concurrent.py --users 20 --requests 50
"""

import argparse
import csv
import os
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import neo4j_littlex_schema as schema


parser = argparse.ArgumentParser(description="Concurrent load benchmark (Neo4j)")
parser.add_argument("-u", "--uri", default=schema.DEFAULT_URI)
parser.add_argument("--user", default=schema.DEFAULT_USER)
parser.add_argument("--password", default=schema.DEFAULT_PASSWORD)
parser.add_argument("--users", default=20, type=int)
parser.add_argument("--requests", default=50, type=int)
parser.add_argument("--concurrency-levels", default="1,5,10,20")
parser.add_argument("--output", default="neo4j_concurrent_results")
args = parser.parse_args()

os.makedirs(args.output, exist_ok=True)

CONCURRENCY_LEVELS = [int(x) for x in args.concurrency_levels.split(",")]
CONCURRENCY_LEVELS = [c for c in CONCURRENCY_LEVELS if c <= args.users]


# Each worker opens its own session against the shared driver. This is
# the supported pattern in the official Neo4j Python driver — sessions
# are NOT thread-safe but the driver itself is, and session creation is
# cheap (it's a handle, not a TCP connection).
def do_read(driver, user_jac_id, results_list, lock):
    t0 = time.perf_counter()
    try:
        with driver.session() as session:
            schema.load_feed(session, user_jac_id)
        elapsed = (time.perf_counter() - t0) * 1000
        with lock:
            results_list.append({"op": "read", "ms": elapsed, "ok": True})
    except Exception:
        elapsed = (time.perf_counter() - t0) * 1000
        with lock:
            results_list.append({"op": "read", "ms": elapsed, "ok": False})


def do_write(driver, user_jac_id, results_list, lock):
    t0 = time.perf_counter()
    try:
        with driver.session() as session:
            schema.create_tweet(session, user_jac_id, f"Write at {time.time():.0f}")
        elapsed = (time.perf_counter() - t0) * 1000
        with lock:
            results_list.append({"op": "write", "ms": elapsed, "ok": True})
    except Exception:
        elapsed = (time.perf_counter() - t0) * 1000
        with lock:
            results_list.append({"op": "write", "ms": elapsed, "ok": False})


def main():
    print(f"Connecting to Neo4j at {args.uri}")
    driver = schema.connect(args.uri, args.user, args.password)
    all_results = []

    try:
        # Setup is single-threaded — keeps the bench self-contained.
        with driver.session() as session:
            schema.reset_database(session)

            print(f"Setting up {args.users} users ...")
            user_ids = []
            for i in range(args.users):
                uid = schema.create_user(session, f"ConcUser_{i}")
                for t in range(5):
                    schema.create_tweet(session, uid, f"Conc user {i} tweet {t}")
                user_ids.append(uid)
                if (i + 1) % 10 == 0:
                    print(f"  Created {i + 1}/{args.users}")

            print("Setting up follow relationships ...")
            for i, uid in enumerate(user_ids):
                for j in range(min(5, len(user_ids) - 1)):
                    target_idx = (i + j + 1) % len(user_ids)
                    schema.follow_user(session, uid, user_ids[target_idx])

            print("Setup complete.\n")

        # ---- Concurrent load ----
        modes = [("read-only", 0), ("mixed-80/20", 20)]
        results_lock = threading.Lock()

        for mode_name, write_pct in modes:
            print(f"=== Mode: {mode_name} ===\n")
            for concurrency in CONCURRENCY_LEVELS:
                print(f"  Concurrency={concurrency}, {args.requests} requests ...")

                # Warm up — drives planner cache for the read path.
                with driver.session() as warm_session:
                    for uid in user_ids[:5]:
                        schema.load_feed(warm_session, uid)

                latencies = []
                start = time.perf_counter()
                with ThreadPoolExecutor(max_workers=concurrency) as executor:
                    futures = []
                    for i in range(args.requests):
                        uid = user_ids[i % len(user_ids)]
                        if write_pct > 0 and (i % int(100 / write_pct)) == 0:
                            futures.append(executor.submit(
                                do_write, driver, uid, latencies, results_lock))
                        else:
                            futures.append(executor.submit(
                                do_read, driver, uid, latencies, results_lock))
                    for f in as_completed(futures):
                        f.result()
                wall_time = (time.perf_counter() - start) * 1000

                ok_times = sorted(l["ms"] for l in latencies if l["ok"])
                errors = sum(1 for l in latencies if not l["ok"])
                if ok_times:
                    p50 = ok_times[len(ok_times) // 2]
                    p95 = ok_times[int(len(ok_times) * 0.95)]
                    p99 = ok_times[int(len(ok_times) * 0.99)]
                    throughput = len(ok_times) / (wall_time / 1000)
                    print(f"    Throughput: {throughput:.1f} req/s  "
                          f"p50={p50:.1f}ms  p95={p95:.1f}ms  p99={p99:.1f}ms")
                    if errors:
                        print(f"    Errors: {errors}/{len(latencies)}")
                    print()
                    all_results.append({
                        "mode": mode_name,
                        "concurrency": concurrency,
                        "throughput_rps": round(throughput, 1),
                        "p50_ms": round(p50, 1),
                        "p95_ms": round(p95, 1),
                        "p99_ms": round(p99, 1),
                        "mean_ms": round(statistics.mean(ok_times), 1),
                        "min_ms": round(min(ok_times), 1),
                        "max_ms": round(max(ok_times), 1),
                        "errors": errors,
                    })
    finally:
        driver.close()

    if not all_results:
        print("No results.")
        return

    csv_path = os.path.join(args.output, "results.csv")
    keys = list(dict.fromkeys(k for r in all_results for k in r.keys()))
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_results)
    print(f"CSV saved to {csv_path}")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return

    fig, axes = plt.subplots(1, 3, figsize=(18, 5))
    for mode_name, _ in [("read-only", 0), ("mixed-80/20", 20)]:
        data = [r for r in all_results if r["mode"] == mode_name]
        if not data:
            continue
        cs = [r["concurrency"] for r in data]
        axes[0].plot(cs, [r["throughput_rps"] for r in data],
                     "o-", label=mode_name, linewidth=2)
        axes[1].plot(cs, [r["p50_ms"] for r in data],
                     "o-", label=f"{mode_name} p50", linewidth=2)
        axes[1].plot(cs, [r["p95_ms"] for r in data],
                     "s--", label=f"{mode_name} p95", linewidth=1.5, alpha=0.7)
        axes[2].plot(cs, [r["mean_ms"] for r in data],
                     "o-", label=mode_name, linewidth=2)

    for ax, ylabel, title in [
        (axes[0], "Throughput (req/s)", "Throughput"),
        (axes[1], "Latency (ms)", "Latency Percentiles"),
        (axes[2], "Latency (ms)", "Mean Latency"),
    ]:
        ax.set_xlabel("Concurrency")
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.grid(True, alpha=0.3)
    axes[0].legend()
    axes[1].legend(fontsize=7)
    axes[2].legend()

    plt.tight_layout()
    chart_path = os.path.join(args.output, "concurrent_benchmark.png")
    plt.savefig(chart_path, dpi=150)
    plt.close()
    print(f"Chart saved to {chart_path}")


if __name__ == "__main__":
    main()
