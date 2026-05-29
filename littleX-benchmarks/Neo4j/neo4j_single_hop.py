"""Single-hop selective benchmark for Neo4j.

Creates users with high fan-out but low selectivity:
  - N follows (Follow edges -> Users nodes) = noise neighbors
  - M tweets  (Post edges -> Tweets nodes)  = target neighbors

We split the execution into two isolated queries to measure:
  ms_my_tweets = time for 1-hop selective query (User -> Tweets)
  ms_follow_tweets = time for 2-hop query (User -> Follows -> Tweets)

Usage:
    python neo4j_single_hop.py -u bolt://localhost:7687 --follows 1000 --tweets 5 -r 5
"""

import argparse
import time
import statistics
from neo4j import GraphDatabase

parser = argparse.ArgumentParser(description='Single-hop selective: INDEX ON vs OFF via Neo4j')
parser.add_argument('-u', '--uri', default='bolt://localhost:7687', help='Neo4j URI')
parser.add_argument('--user', default='neo4j', help='Neo4j username')
parser.add_argument('--password', default='password', help='Neo4j password')
parser.add_argument('--follows', default=100, type=int, help='Number of Follow edges (noise)')
parser.add_argument('--tweets', default=5, type=int, help='Number of Post->Tweet edges (targets)')
parser.add_argument('-r', '--runs', default=5, type=int, help='Timed runs per mode')
args = parser.parse_args()

total = args.follows + args.tweets
selectivity = (args.tweets / total * 100) if total > 0 else 0

print(f'Single-hop benchmark: {args.follows} follows + {args.tweets} tweets')
print(f'Fan-out={total}, selectivity={selectivity:.1f}%')
print()

def extract_db_hits(profile_tree):
    """Recursively extract db_hits from Neo4j PROFILE execution tree."""
    if not profile_tree: return 0
    hits = profile_tree.get("dbHits", 0)
    for child in profile_tree.get("children", []):
        hits += extract_db_hits(child)
    return hits

def setup_environment(session, runs, follows, tweets):
    print('Cleaning database and creating isolated users...')
    deleted = 1
    while deleted > 0:
        res = session.run("MATCH (n) WITH n LIMIT 10000 DETACH DELETE n RETURN count(n) AS c")
        deleted = res.single()["c"]
        if deleted > 0:
            print(f"  -> Swept {deleted} nodes from the database...")

    session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (u:Users) REQUIRE u.id IS UNIQUE")
    session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (t:Tweets) REQUIRE t.id IS UNIQUE")
    
    off_warm_uid = "sh_off_warm"
    on_warm_uid = "sh_on_warm"
    off_cold_uids = [f"sh_off_cold_{i}" for i in range(runs)]
    on_cold_uids = [f"sh_on_cold_{i}" for i in range(runs)]
    
    all_uids = [off_warm_uid, on_warm_uid] + off_cold_uids + on_cold_uids
    
    for i, uid in enumerate(all_uids):
        session.run("CREATE (:Users {id: $uid})", uid=uid)
        if tweets > 0:
            session.run("""
                MATCH (u:Users {id: $uid})
                UNWIND range(1, $n) AS i
                CREATE (u)-[:Posts]->(:Tweets {id: $uid + '_t_' + toString(i)})
            """, uid=uid, n=tweets)
        if follows > 0:
            session.run("""
                MATCH (u:Users {id: $uid})
                UNWIND range(1, $n) AS i
                CREATE (u)-[:Follows]->(:Users {id: $uid + '_f_' + toString(i)})
            """, uid=uid, n=follows)
        if (i + 1) % 5 == 0:
            print(f'  Created {i+1}/{len(all_uids)} benchmark environments')
            
    print('Setup complete.\n')
    return off_warm_uid, on_warm_uid, off_cold_uids, on_cold_uids

def execute_queries(session, uid, index_enabled):
    """Executes the split phases to isolate ms_my_tweets from ms_follow_tweets."""
    if index_enabled == 'false':
        # INDEX OFF: Force scanning all edges and filtering by label
        q_my = """
        PROFILE MATCH (u:Users {id: $uid})-[r]->(n) WHERE 'Tweets' IN labels(n) RETURN count(n) AS c
        """
        q_follow = """
        PROFILE MATCH (u:Users {id: $uid})-[r1]->(f)-[r2]->(t) WHERE 'Users' IN labels(f) AND 'Tweets' IN labels(t) RETURN count(t) AS c
        """
    else:
        # INDEX ON: Native Relationship Types
        q_my = """
        PROFILE MATCH (u:Users {id: $uid})-[:Posts]->(t:Tweets) RETURN count(t) AS c
        """
        q_follow = """
        PROFILE MATCH (u:Users {id: $uid})-[:Follows]->(f:Users)-[:Posts]->(t:Tweets) RETURN count(t) AS c
        """

    # --- Phase 1: My Tweets (1-Hop Selective) ---
    t_start_my = time.perf_counter()
    res_my = session.run(q_my, uid=uid)
    record_my = res_my.single()
    summary_my = res_my.consume()
    ms_my_tweets = (time.perf_counter() - t_start_my) * 1000

    # --- Phase 2: Follow Tweets (2-Hop) ---
    t_start_f = time.perf_counter()
    res_follow = session.run(q_follow, uid=uid)
    record_follow = res_follow.single()
    summary_follow = res_follow.consume()
    ms_follow_tweets = (time.perf_counter() - t_start_f) * 1000

    total_ms = ms_my_tweets + ms_follow_tweets
    # Combine dbHits to mimic Jaseci's l1_after total count
    total_db_hits = extract_db_hits(summary_my.profile) + extract_db_hits(summary_follow.profile)

    return ms_my_tweets, ms_follow_tweets, total_ms, total_db_hits

def run_mode(session, label, index_enabled, runs, warm_uid, cold_uids):
    print(f'--- {label} WARM ({runs} runs) ---')
    execute_queries(session, warm_uid, index_enabled) # Warm-up
    
    warm_single = []
    warm_total = []
    for i in range(runs):
        ms_my, ms_follow, total_ms, db_hits = execute_queries(session, warm_uid, index_enabled)
        warm_single.append(ms_my)
        warm_total.append(total_ms)
        print(f'  my_tweets={ms_my:.3f}ms  follow_tweets={ms_follow:.3f}ms  total={total_ms:.3f}ms  dbHits={db_hits}')

    print(f'--- {label} COLD ({runs} runs) ---')
    cold_single = []
    cold_total = []
    for i in range(runs):
        ms_my, ms_follow, total_ms, db_hits = execute_queries(session, cold_uids[i], index_enabled)
        cold_single.append(ms_my)
        cold_total.append(total_ms)
        print(f'  my_tweets={ms_my:.3f}ms  follow_tweets={ms_follow:.3f}ms  total={total_ms:.3f}ms  dbHits={db_hits}')
    print()
    return warm_single, cold_single, warm_total, cold_total

def main():
    driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
    
    with driver.session() as session:
        off_warm_uid, on_warm_uid, off_cold_uids, on_cold_uids = setup_environment(
            session, args.runs, args.follows, args.tweets
        )
        
        off_ws, off_cs, off_wt, off_ct = run_mode(session, 'INDEX OFF', 'false', args.runs, off_warm_uid, off_cold_uids)
        on_ws, on_cs, on_wt, on_ct = run_mode(session, 'INDEX ON', 'true', args.runs, on_warm_uid, on_cold_uids)

        print('=' * 70)
        print(f'RESULTS (fan-out={total}, selectivity={selectivity:.3f}%)')
        print('=' * 70)

        def s(t):
            return f'mean={statistics.mean(t):.3f}ms  med={statistics.median(t):.3f}ms  min={min(t):.3f}ms'

        print(f'\n[profile-->(?:Tweet)] — single-hop selective query:')
        print(f'  OFF warm:  {s(off_ws)}')
        print(f'  OFF cold:  {s(off_cs)}')
        print(f'  ON  warm:  {s(on_ws)}')
        print(f'  ON  cold:  {s(on_cs)}')

        print(f'\nFull traversal (profile + follow + tweets):')
        print(f'  OFF warm:  {s(off_wt)}')
        print(f'  OFF cold:  {s(off_ct)}')
        print(f'  ON  warm:  {s(on_wt)}')
        print(f'  ON  cold:  {s(on_ct)}')

        off_med = statistics.median(off_cs)
        on_med = statistics.median(on_cs)
        if on_med > 0 and off_med > 0:
            print(f'\nSingle-hop cold: OFF={off_med:.3f}ms  ON={on_med:.3f}ms  '
                  f'Speedup={off_med/on_med:.2f}x')

    driver.close()

if __name__ == "__main__":
    main()