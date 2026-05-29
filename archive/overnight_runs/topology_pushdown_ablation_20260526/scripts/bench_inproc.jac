"""In-process bench for the N2 ablation.

Runs the same LittleX-shaped workload as bench_app.jac, but entirely in the
in-memory backend (no jac-scale, no Mongo, no HTTP boundary). This is the
configuration where VolatileMemory's capability declaration actually
matters — when running through jac-scale + MongoBackend the in-memory L1
is bypassed for the heavyweight L3, so we'd never observe the N2 path
otherwise.

Sweeps the same fan_out levels as the HTTP bench (100, 200, 500) at fixed
5% own-tweet selectivity. Workload + trial counts come from env vars so the
same script drives both with-N2 and without-N2 runs:

  N2_TAG          label embedded in every CSV row (e.g. 'ablation-00-inproc')
  N2_WARMUP       warmup trials per workload (default 5)
  N2_TRIALS       measured trials per workload (default 30)
  N2_OUT          CSV output path (default ./results/<tag>-inproc.csv)
  JAC_PHASE_TIMING must be set to 1 — the script asserts and bails otherwise
"""

import os;
import csv;
import from time { perf_counter }
import from pathlib { Path }
import from jaclang.runtimelib.phase_timer { reset as pt_reset, snapshot as pt_snap, enabled as pt_enabled }


node Profile {
    has name: str = "",
        followers: int = 0,
        active: bool = True;
}

node Tweet {
    has content: str = "",
        author: str = "",
        likes: int = 0;
}

edge Post {}
edge Follow {}


# (me_tweets, follows, tweets_per_follow, label) — same shape as HTTP bench
glob WORKLOADS = [
    (5,   95,   2, "fanout_100_sel_5pct"),
    (10,  190,  2, "fanout_200_sel_5pct"),
    (25,  475,  2, "fanout_500_sel_5pct"),
];


"""Build the workload graph rooted at root(). Returns the viewer Profile."""
def _populate(me_tweets: int, follows: int, tweets_per_follow: int) -> any {
    me = Profile(name="viewer");
    root() ++> me;
    for i in range(me_tweets) {
        me +>:Post():+> Tweet(
            content=f"my tweet {i}", author="viewer", likes=i % 100
        );
    }
    for f in range(follows) {
        other = Profile(name=f"user_{f}", followers=f);
        root() ++> other;
        me +>:Follow():+> other;
        for t in range(tweets_per_follow) {
            other +>:Post():+> Tweet(
                content=f"u{f} tweet {t}",
                author=f"user_{f}",
                likes=(f + t) % 100
            );
        }
    }
    return me;
}


"""Delete every Profile + Tweet under root() so consecutive workloads start
from an empty graph."""
def _clear_graph -> None {
    for prof in [root()-->[?:Profile]] {
        for tw in [prof-->[?:Tweet]] {
            del tw;
        }
        del prof;
    }
}


"""One bench_feed equivalent against an already-populated graph."""
def _one_trial(me: any) -> dict {
    pt_reset();
    os.environ["JAC_PHASE_TIMING"] = "1";

    t0 = perf_counter();

    # Own tweets
    t_own_start = perf_counter();
    own = [me-->[?:Tweet]];
    t_own = perf_counter();

    # Followed tweets (two-hop)
    t_follow_start = perf_counter();
    follow_tweets = [me->:Follow:->[?:Profile]-->[?:Tweet]];
    t_follow = perf_counter();

    # Selective query (predicate on likes) — exercises field_pushdown
    t_sel_start = perf_counter();
    high_like = [me-->[?:Tweet, likes > 80]];
    t_sel = perf_counter();

    t1 = perf_counter();
    snap = pt_snap();
    pt_reset();

    return {
        "n_own": len(own),
        "n_follow": len(follow_tweets),
        "n_highlike": len(high_like),
        "ms_total": (t1 - t0) * 1000.0,
        "ms_own_tweets": (t_own - t_own_start) * 1000.0,
        "ms_follow_tweets": (t_follow - t_follow_start) * 1000.0,
        "ms_highlike": (t_sel - t_sel_start) * 1000.0,
        "phases": snap
    };
}


def _row_from_trial(tag: str, wl: tuple, trial: int, rep: dict) -> dict {
    (me_tweets, follows, per, label) = wl;
    out: dict = {
        "branch": tag,
        "workload": label,
        "trial": trial,
        "me_tweets": me_tweets,
        "follows": follows,
        "tweets_per_follow": per,
        "n_own": rep["n_own"],
        "n_follow": rep["n_follow"],
        "n_highlike": rep["n_highlike"],
        "ms_total": rep["ms_total"],
        "ms_own_tweets": rep["ms_own_tweets"],
        "ms_follow_tweets": rep["ms_follow_tweets"],
        "ms_highlike": rep["ms_highlike"]
    };
    for (name, data) in rep["phases"].items() {
        out[f"phase_{name}_count"] = data["count"];
        out[f"phase_{name}_total_ms"] = data["total_ms"];
        out[f"phase_{name}_max_ms"] = data["max_ms"];
    }
    return out;
}


def _write_csv(path: Path, rows: list) -> None {
    if not rows {
        path.write_text("");
        return;
    }
    keys: list = [];
    seen: set = set();
    for r in rows {
        for k in r {
            if k not in seen {
                keys.append(k);
                seen.add(k);
            }
        }
    }
    f = path.open("w", newline="");
    try {
        w = csv.DictWriter(f, fieldnames=keys);
        w.writeheader();
        w.writerows(rows);
    } finally {
        f.close();
    }
}


with entry {
    tag = os.environ.get("N2_TAG", "ablation-N2-inproc");
    warmup = int(os.environ.get("N2_WARMUP", "5"));
    trials = int(os.environ.get("N2_TRIALS", "30"));
    out_path = os.environ.get("N2_OUT", "");
    if not out_path {
        out_path = str(Path(__file__).parent / "results" / f"{tag}.csv");
    }
    out = Path(out_path);
    out.parent.mkdir(parents=True, exist_ok=True);

    os.environ["JAC_PHASE_TIMING"] = "1";
    os.environ["JAC_TOPOLOGY_INDEX"] = os.environ.get("JAC_TOPOLOGY_INDEX", "1");
    pt_reset();
    assert pt_enabled(), "JAC_PHASE_TIMING must be on for this bench";

    print(f"[inproc] tag={tag} warmup={warmup} trials={trials} out={out}");
    rows: list = [];
    for wl in WORKLOADS {
        (me_tweets, follows, per, label) = wl;
        print(f"[inproc] populating {label} ...");
        t_pop = perf_counter();
        me = _populate(me_tweets, follows, per);
        print(f"[inproc]   populated in {(perf_counter() - t_pop):.2f}s");

        for i in range(warmup) {
            _one_trial(me);
        }
        ok = 0;
        for i in range(trials) {
            rep = _one_trial(me);
            rows.append(_row_from_trial(tag, wl, i, rep));
            ok += 1;
        }
        print(f"[inproc]   {ok}/{trials} trials ok");
        _clear_graph();
    }

    _write_csv(out, rows);
    print(f"[inproc] wrote {len(rows)} rows -> {out}");
}
