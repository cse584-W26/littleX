"""Initialize a Neo4j instance with the full LittleX schema.

Wipes the database, installs Profile/Tweet/Channel uniqueness constraints
(which create the indices the benchmarks rely on), and optionally seeds it
from little_x_dataset.json so the database is in a known shape before any
benchmark runs.

This is the Neo4j analogue of running `import_data.py` against the Jac /
SQLAlchemy backends. It is the prerequisite for `neo4j_filter_pushdown.py`
and the rebuilt `neo4j_evaluation.py`.

Usage:
    python neo4j_init_littlex.py                 # wipe + constraints only
    python neo4j_init_littlex.py --seed          # also seed from dataset
"""

import argparse
import json
import os
import time
from datetime import datetime, timezone

import neo4j_littlex_schema as schema


parser = argparse.ArgumentParser(description="Initialize Neo4j with the LittleX schema")
parser.add_argument("-u", "--uri", default=schema.DEFAULT_URI)
parser.add_argument("--user", default=schema.DEFAULT_USER)
parser.add_argument("--password", default=schema.DEFAULT_PASSWORD)
parser.add_argument("--seed", action="store_true",
                    help="Seed from little_x_dataset.json after schema setup")
parser.add_argument("--dataset", default="../little_x_dataset.json",
                    help="Path to little_x_dataset.json (only with --seed)")
args = parser.parse_args()


def seed_from_dataset(session, dataset_path):
    """Seed the DB with the same little_x_dataset.json used by the Jac side.

    Builds Profile/Tweet nodes and FOLLOW/POST relationships using batched
    UNWIND statements (much faster than per-row CREATEs).
    """
    if not os.path.exists(dataset_path):
        print(f"  ! Dataset not found at {dataset_path} — skipping seed.")
        return

    print(f"  Loading {dataset_path} ...")
    with open(dataset_path, "r") as f:
        data = json.load(f)

    profiles = []
    tweets = []
    posts = []
    follows = []
    now = datetime.now(timezone.utc).isoformat()

    for username, payload in data.items():
        prof_id = f"seed_profile_{username}"
        profiles.append({
            "jac_id": prof_id,
            "username": username,
            "bio": payload.get("bio", ""),
            "created_at": now,
        })
        for i, t in enumerate(payload.get("tweets", [])):
            tid = f"seed_tweet_{username}_{i}"
            tweets.append({
                "jac_id": tid,
                "content": t.get("content", ""),
                "author_username": username,
                "created_at": t.get("timestamp", now),
                "likes": [],
                "comments": [],
            })
            posts.append({"author_jac_id": prof_id, "tweet_jac_id": tid})
        for followee in payload.get("following", []):
            follows.append({
                "follower_username": username,
                "followee_username": followee,
            })

    print(f"  Importing {len(profiles)} profiles, {len(tweets)} tweets, "
          f"{len(posts)} post-edges, {len(follows)} follow-edges...")

    session.run(
        """
        UNWIND $rows AS row
        CREATE (:Profile {
            jac_id: row.jac_id,
            username: row.username,
            bio: row.bio,
            created_at: row.created_at
        })
        """,
        rows=profiles,
    )

    session.run(
        """
        UNWIND $rows AS row
        CREATE (:Tweet {
            jac_id: row.jac_id,
            content: row.content,
            author_username: row.author_username,
            created_at: row.created_at,
            likes: row.likes,
            comments: row.comments
        })
        """,
        rows=tweets,
    )

    session.run(
        """
        UNWIND $rows AS row
        MATCH (p:Profile {jac_id: row.author_jac_id})
        MATCH (t:Tweet   {jac_id: row.tweet_jac_id})
        MERGE (p)-[:POST]->(t)
        """,
        rows=posts,
    )

    # Note: follows in the dataset use usernames; map via username -> profile.
    session.run(
        """
        UNWIND $rows AS row
        MATCH (a:Profile {username: row.follower_username})
        MATCH (b:Profile {username: row.followee_username})
        MERGE (a)-[:FOLLOW]->(b)
        """,
        rows=follows,
    )


def main():
    print(f"Connecting to Neo4j at {args.uri} ...")
    driver = schema.connect(args.uri, args.user, args.password)
    try:
        with driver.session() as session:
            print("[1/3] Wiping existing data ...")
            session.run("MATCH (n) DETACH DELETE n")

            print("[2/3] Installing LittleX schema constraints ...")
            schema.ensure_constraints(session)
            for c in schema.CONSTRAINTS:
                print(f"      {c.split(' FOR ')[0].split(' IF ')[0]}")

            if args.seed:
                print("[3/3] Seeding from dataset ...")
                t0 = time.time()
                seed_from_dataset(session, args.dataset)
                print(f"      Seed complete in {time.time() - t0:.2f}s")
            else:
                print("[3/3] Skipping dataset seed (use --seed to enable).")

        print("Done. Database is ready for benchmarks.")
    finally:
        driver.close()


if __name__ == "__main__":
    main()
