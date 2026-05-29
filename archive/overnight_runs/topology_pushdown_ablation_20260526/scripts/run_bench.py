"""Drive bench_app.jac over the HTTP path, sweep workloads, dump CSV.

One invocation = one ablation point. The caller is responsible for starting
the jac-scale server with the right configuration for the branch being
measured (the script just talks to whatever's listening on $BENCH_PORT).

Output CSV columns:
  branch,workload,trial,me_tweets,follows,tweets_per_follow,
  ms_total,ms_resolve_viewer,ms_own_tweets,ms_follow_tweets,
  phase_<name>_count, phase_<name>_total_ms, phase_<name>_max_ms ...

The phase columns are derived from whatever phases come back in the report,
which lets us add new instrumentation sites without changing the driver.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_HOST = os.environ.get("BENCH_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("BENCH_PORT", "8765"))
DEFAULT_BRANCH = os.environ.get("ABLATION_BRANCH", "ablation-00-baseline")

# (me_tweets, follows, tweets_per_follow, label). Mirrors Chart 01 sweeps:
# fan_out grows at fixed 5% own-tweet selectivity. We cap at 500 because the
# walker-driven populate at fanout=1000 takes minutes (1950 individual inserts);
# fanout=1000 should be a separate sweep with a batched populate path.
WORKLOADS = [
    (5,   95,   2, "fanout_100_sel_5pct"),
    (10,  190,  2, "fanout_200_sel_5pct"),
    (25,  475,  2, "fanout_500_sel_5pct"),
]
WARMUP_TRIALS = 5
MEASURED_TRIALS = 30


def _http_json(method: str, url: str, body: dict | None = None,
               token: str | None = None, timeout: int = 120) -> dict:
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body).encode()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def wait_ready(base: str, deadline_s: int = 90) -> None:
    end = time.time() + deadline_s
    last_err = None
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"{base}/openapi.json", timeout=5) as r:
                r.read(64)
                return
        except Exception as e:
            last_err = e
            time.sleep(0.5)
    raise RuntimeError(f"server at {base} not ready in {deadline_s}s: {last_err}")


def get_token(base: str, email: str, password: str) -> str:
    body_id = {"type": "email", "value": email}
    cred = {"type": "password", "password": password}
    # Register is idempotent enough for our purposes (a 409 just means already exists)
    _http_json("POST", f"{base}/user/register",
               {"identities": [body_id], "credential": cred})
    login = _http_json("POST", f"{base}/user/login",
                       {"identity": body_id, "credential": cred})
    if not login.get("ok"):
        raise RuntimeError(f"login failed: {login}")
    return login["data"]["token"]


def call_walker(base: str, token: str, name: str, payload: dict,
                timeout: int = 120) -> dict:
    out = _http_json("POST", f"{base}/walker/{name}", payload,
                     token=token, timeout=timeout)
    if not out.get("ok"):
        raise RuntimeError(f"walker {name} failed: {out}")
    reports = out["data"].get("reports") or []
    if not reports:
        raise RuntimeError(f"walker {name} returned no reports: {out}")
    return reports[0]


def collect_phase_keys(rows: list[dict]) -> list[str]:
    keys: set[str] = set()
    for r in rows:
        for ph in r.get("phases", {}):
            keys.add(ph)
    return sorted(keys)


def flatten_row(branch: str, workload: tuple, trial: int, rep: dict) -> dict:
    (me, follows, per, label) = workload
    flat = {
        "branch": branch,
        "workload": label,
        "trial": trial,
        "me_tweets": me,
        "follows": follows,
        "tweets_per_follow": per,
        "ms_total": rep["ms_total"],
        "ms_resolve_viewer": rep["ms_resolve_viewer"],
        "ms_own_tweets": rep["ms_own_tweets"],
        "ms_follow_tweets": rep["ms_follow_tweets"],
        "n_own": rep["n_own"],
        "n_follow": rep["n_follow"],
    }
    for name, data in rep.get("phases", {}).items():
        flat[f"phase_{name}_count"] = data["count"]
        flat[f"phase_{name}_total_ms"] = data["total_ms"]
        flat[f"phase_{name}_max_ms"] = data["max_ms"]
    return flat


def write_csv(out_path: Path, rows: list[dict]) -> None:
    if not rows:
        out_path.write_text("")
        return
    # Union of all keys across rows so per-phase columns aren't dropped
    keys: list[str] = []
    seen: set[str] = set()
    for r in rows:
        for k in r:
            if k not in seen:
                keys.append(k)
                seen.add(k)
    with out_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def summarize(rows: list[dict]) -> None:
    by_wl: dict[str, list[dict]] = {}
    for r in rows:
        by_wl.setdefault(r["workload"], []).append(r)
    print(f"\n{'workload':<24s} {'n':>3s} {'median_ms':>10s} {'p95_ms':>10s} "
          f"{'n_own':>6s} {'n_follow':>9s}")
    for wl in sorted(by_wl):
        ms = sorted(r["ms_total"] for r in by_wl[wl])
        med = statistics.median(ms)
        p95 = ms[max(0, int(0.95 * len(ms)) - 1)]
        r0 = by_wl[wl][0]
        print(f"{wl:<24s} {len(ms):>3d} {med:>10.3f} {p95:>10.3f} "
              f"{r0['n_own']:>6d} {r0['n_follow']:>9d}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--branch", default=DEFAULT_BRANCH,
                    help="Label that goes into the CSV (e.g. ablation-00-baseline)")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--out", default=None,
                    help="CSV output path (default: ./results/<branch>.csv)")
    ap.add_argument("--trials", type=int, default=MEASURED_TRIALS)
    ap.add_argument("--warmup", type=int, default=WARMUP_TRIALS)
    ap.add_argument("--email", default=f"bench-{int(time.time())}@example.com",
                    help="Fresh email per run avoids stale-root issues")
    ap.add_argument("--password", default="bench-pass-123")
    args = ap.parse_args()

    base = f"http://{args.host}:{args.port}"
    out = Path(args.out) if args.out else Path(__file__).parent / "results" / f"{args.branch}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)

    print(f"[bench] waiting for {base} ...", flush=True)
    wait_ready(base)
    print(f"[bench] server ready; authenticating as {args.email}", flush=True)
    token = get_token(base, args.email, args.password)

    all_rows: list[dict] = []
    for wl in WORKLOADS:
        (me, follows, per, label) = wl
        print(f"\n[bench] workload={label} me_tweets={me} follows={follows} per={per}", flush=True)
        print("[bench]   populate ...", flush=True)
        t_pop = time.time()
        # Bigger workloads can take minutes to insert via walker — give plenty of room.
        info = call_walker(base, token, "populate",
                           {"me_tweets": me, "follows": follows,
                            "tweets_per_follow": per, "clear": True},
                           timeout=1800)
        print(f"[bench]   populated in {time.time() - t_pop:.1f}s: {info}", flush=True)

        # Warmup
        for i in range(args.warmup):
            try:
                call_walker(base, token, "bench_feed",
                            {"tag": f"{label}_warmup_{i}"}, timeout=600)
            except Exception as e:
                print(f"[bench]   warmup {i} failed: {e}", flush=True)

        # Measured — keep going on individual failures so a single bad run
        # doesn't kill the whole sweep.
        ok = 0
        for i in range(args.trials):
            try:
                rep = call_walker(base, token, "bench_feed",
                                  {"tag": f"{label}_t{i}"}, timeout=600)
                all_rows.append(flatten_row(args.branch, wl, i, rep))
                ok += 1
            except Exception as e:
                print(f"[bench]   trial {i} failed: {e}", flush=True)
        print(f"[bench]   {ok}/{args.trials} measured trials ok", flush=True)

    write_csv(out, all_rows)
    print(f"\n[bench] wrote {len(all_rows)} rows → {out}", flush=True)
    summarize(all_rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
