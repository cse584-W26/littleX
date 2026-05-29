"""
Bar chart: LittleX Lines of Code by Coding Framework — SLOC vs DBLOC.

Data is scoped to the 8 common endpoints across all four baselines:
    setup_profile, load_feed, get_profile, follow_user,
    create_tweet, delete_tweet, like_tweet, create_channel.

Jac values are PROJECTED, assuming idiomatic refactor with ergonomic
helpers (to_dict abilities on node archetypes, profile-lookup helper,
list comprehensions in place of append-loops). All helpers are counted
inside the Jac SLOC, not hidden in library imports.
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent

FRAMEWORKS = ["Jac", "Neo4j", "Hand-Tuned Postgres", "SQLAlchemy"]
SLOC = [135, 268, 408, 379]
DBLOC = [30, 137, 243, 257]

LOC_COLOR = "#4A90E2"   # blue — matches screenshot
DBLOC_COLOR = "#8BC34A"  # green — matches screenshot


def plot(out_path: Path) -> None:
    x = np.arange(len(FRAMEWORKS))
    width = 0.38

    fig, ax = plt.subplots(figsize=(9.5, 6))

    bars_loc = ax.bar(x - width / 2, SLOC, width, label="LOC", color=LOC_COLOR)
    bars_db = ax.bar(x + width / 2, DBLOC, width, label="DBLOC", color=DBLOC_COLOR)

    for bars in (bars_loc, bars_db):
        for b in bars:
            h = b.get_height()
            ax.text(
                b.get_x() + b.get_width() / 2,
                h + 5,
                str(int(h)),
                ha="center",
                va="bottom",
                fontsize=9,
                color="#333",
            )

    ax.set_xticks(x)
    ax.set_xticklabels(FRAMEWORKS)
    ax.set_xlabel("Coding Framework")
    ax.set_ylabel("Lines of Code")
    ax.set_ylim(0, 520)
    ax.set_yticks([0, 125, 250, 375, 500])
    ax.grid(axis="y", linestyle="-", linewidth=0.4, color="#DDD", zorder=0)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper right", ncol=2, frameon=False, fontsize=10)
    ax.set_title(
        "LittleX Lines of Code by Coding Framework",
        fontsize=14,
        pad=15,
    )

    fig.tight_layout()
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    plot(HERE / "loc_dbloc_refactored.png")
    plot(HERE / "loc_dbloc_refactored.pdf")
