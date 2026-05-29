"""LittleX-shaped workload for the topology/pushdown ablation study.

Graph shape: root --owns--> Profile --[Post]--> Tweet
                                    --[Follow]--> Profile --[Post]--> Tweet

The bench_feed walker runs the canonical "give me my own tweets + tweets
from people I follow" query and reports phase-by-phase timing captured by
the `phase_timer` module wired into the planner + Mongo backend.
"""

import os;
import from time { perf_counter }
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


"""Build the bench graph. Idempotent across runs because clear_all wipes first.

Workload knobs:
  - me_tweets:        own tweets attached to the viewer profile (the 5% case
                      from Chart 01 is `me_tweets = 0.05 * (me_tweets + follows)`).
  - follows:          number of profiles the viewer follows.
  - tweets_per_follow each followed profile posts this many tweets.
"""
walker populate {
    has me_tweets: int = 50,
        follows: int = 950,
        tweets_per_follow: int = 5,
        clear: bool = True;

    can run with Root entry {
        if self.clear {
            for prof in [-->[?:Profile]] {
                for tw in [prof-->[?:Tweet]] {
                    del tw;
                }
                del prof;
            }
        }

        me = Profile(name="viewer");
        root() ++> me;
        for i in range(self.me_tweets) {
            me +>:Post():+> Tweet(
                content=f"my tweet {i}", author="viewer", likes=i % 100
            );
        }
        for f in range(self.follows) {
            other = Profile(name=f"user_{f}", followers=f);
            root() ++> other;
            me +>:Follow():+> other;
            for t in range(self.tweets_per_follow) {
                other +>:Post():+> Tweet(
                    content=f"u{f} tweet {t}",
                    author=f"user_{f}",
                    likes=(f + t) % 100
                );
            }
        }
        report {
            "profiles": 1 + self.follows,
            "own_tweets": self.me_tweets,
            "follow_tweets": self.follows * self.tweets_per_follow,
            "fan_out": self.me_tweets + self.follows
        };
    }
}


"""Run the LittleX feed traversal once and report aggregate + per-phase timing."""
walker bench_feed {
    has tag: str = "";

    can run with Root entry {
        pt_reset();
        os.environ["JAC_PHASE_TIMING"] = "1";

        t0 = perf_counter();

        t_profile_start = perf_counter();
        viewers = [-->[?:Profile, name == "viewer"]];
        t_profile = perf_counter();
        if not viewers {
            report {"error": "no viewer"};
            disengage;
        }
        me = viewers[0];

        # Own tweets — the headline traversal for Chart 01
        t_own_start = perf_counter();
        own = [me-->[?:Tweet]];
        t_own = perf_counter();

        # Followed tweets — two-hop
        t_follow_start = perf_counter();
        follow_tweets = [me->:Follow:->[?:Profile]-->[?:Tweet]];
        t_follow = perf_counter();

        t1 = perf_counter();
        snap = pt_snap();
        pt_reset();

        report {
            "tag": self.tag,
            "pt_enabled": pt_enabled(),
            "n_own": len(own),
            "n_follow": len(follow_tweets),
            "ms_total": (t1 - t0) * 1000.0,
            "ms_resolve_viewer": (t_profile - t_profile_start) * 1000.0,
            "ms_own_tweets": (t_own - t_own_start) * 1000.0,
            "ms_follow_tweets": (t_follow - t_follow_start) * 1000.0,
            "phases": snap
        };
    }
}


"""Strip all bench data under root — used between ablation runs."""
walker clear_all {
    can run with Root entry {
        n: int = 0;
        for prof in [-->[?:Profile]] {
            for tw in [prof-->[?:Tweet]] {
                del tw;
                n += 1;
            }
            del prof;
            n += 1;
        }
        report {"removed": n};
    }
}
