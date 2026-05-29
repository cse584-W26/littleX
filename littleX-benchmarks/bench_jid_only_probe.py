"""Isolation probe — Jac walker that returns only jid(t) per tweet.

Same selectivity sweep (fan_out=200), same setup, but hits
/walker/load_own_tweets_jid_only instead of /walker/load_own_tweets.
If this probe's curve matches the full-walker curve, the slope is
Python envelope serialization, not per-attribute anchor hydration.
"""

import argparse, csv, os, statistics, time
import requests

CONFIGS = [(200, 4, 196, 2.0), (200, 10, 190, 5.0), (200, 20, 180, 10.0),
           (200, 40, 160, 20.0), (200, 100, 100, 50.0)]
PASSWORD = "testte"


def mkargs():
    p = argparse.ArgumentParser()
    p.add_argument("-u", "--url", default="http://localhost:8080")
    p.add_argument("-r", "--runs", type=int, default=5)
    p.add_argument("--warmup", type=int, default=20)
    p.add_argument("--output", default="jid_only_results")
    return p.parse_args()


def main():
    args = mkargs()
    os.makedirs(args.output, exist_ok=True)
    rows = []
    for idx, (fan_out, n_tweets, n_channels, sel) in enumerate(CONFIGS):
        print(f"[{idx+1}/5] sel={sel}% tweets={n_tweets} channels={n_channels}")
        s = requests.Session()
        email = f"jidonly_{idx}_{int(time.time())}@b.com"
        s.post(f"{args.url}/user/register", json={"username": email, "password": PASSWORD})
        r = s.post(f"{args.url}/user/login", json={"username": email, "password": PASSWORD})
        body = r.json()
        tok = body.get("token") or body.get("data", {}).get("token")
        s.headers["Authorization"] = f"Bearer {tok}"
        s.post(f"{args.url}/walker/setup_profile",
               json={"username": f"JidOnly_{idx}", "bio": ""})
        print(f"  setup: {n_tweets} tweets, {n_channels} channels")
        for i in range(n_tweets):
            s.post(f"{args.url}/walker/create_tweet", json={"content": f"t{i}"})
        for i in range(n_channels):
            s.post(f"{args.url}/walker/create_channel",
                   json={"name": f"ch{idx}_{i}", "description": ""})
        for _ in range(args.warmup):
            s.post(f"{args.url}/walker/load_own_tweets_jid_only", json={})
        times = []
        for _ in range(args.runs):
            t0 = time.perf_counter()
            r = s.post(f"{args.url}/walker/load_own_tweets_jid_only", json={})
            times.append((time.perf_counter() - t0) * 1000)
            r.raise_for_status()
        row = {
            "fan_out": fan_out, "n_tweets": n_tweets, "n_channels": n_channels,
            "selectivity_pct": sel,
            "median_ms": round(statistics.median(times), 3),
            "mean_ms": round(statistics.mean(times), 3),
            "min_ms": round(min(times), 3),
            "max_ms": round(max(times), 3),
        }
        rows.append(row)
        print(f"  median={row['median_ms']} ms  min={row['min_ms']} ms")
    with open(os.path.join(args.output, "results.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader(); w.writerows(rows)
    print(f"wrote {args.output}/results.csv")


if __name__ == "__main__":
    main()
