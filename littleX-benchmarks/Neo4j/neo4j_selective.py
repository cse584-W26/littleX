"""Selective workload benchmark for topology index (Neo4j Version).

Creates users with high fan-out but low selectivity:
  - N follows (Follows edges -> Users nodes) = noise
  - M tweets  (Posts edges -> Tweets nodes)  = targets

Compares INDEX ON (Relationship traversal) vs INDEX OFF (Full edge scan) 
in both WARM (cached) and COLD (un-cached) states.

Usage:
    python neo4j_selective.py -u bolt://localhost:7687 --follows 100 --tweets 5 -r 5
"""

import argparse
import time
import statistics
from neo4j import GraphDatabase

parser = argparse.ArgumentParser(description='Selective workload: INDEX ON vs OFF in Neo4j')
parser.add_argument('-u', '--uri', default='bolt://localhost:7687', help='Neo4j URI')
parser.add_argument('--user', default='neo4j', help='Neo4j username')
parser.add_argument('--password', default='password', help='Neo4j password')
parser.add_argument('--follows', default=100, type=int, help='Number of users to follow (noise edges)')
parser.add_argument('--tweets', default=5, type=int, help='Number of tweets to create (target edges)')
parser.add_argument('-r', '--runs', default=5, type=int, help='Number of timed runs per mode')
args = parser.parse_args()

total_edges = args.follows + args.tweets
selectivity = (args.tweets / total_edges * 100) if total_edges > 0 else 0

print(f'Selective workload: {args.follows} follows + {args.tweets} tweets '
      f'(fan-out={total_edges}, selectivity={selectivity:.3f}%)')
print()

def extract_db_hits(profile_tree):
    """Recursively extract db_hits from Neo4j PROFILE execution tree."""
    if not profile_tree: return 0
    hits = profile_tree.get("dbHits", 0)
    for child in profile_tree.get("children", []):
        hits += extract_db_hits(child)
    return hits

def setup_environment(session, runs, follows, tweets):
    """Clears DB and sets up isolated users for strict cold/warm testing."""
    print('Cleaning database and ensuring indices...')
    session.run("MATCH (n) DETACH DELETE n")
    session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (u:Users) REQUIRE u.id IS UNIQUE")
    session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (t:Tweets) REQUIRE t.id IS UNIQUE")
    
    # Generate unique user IDs for strict caching control
    off_warm_uid = "bench_off_warm"
    on_warm_uid = "bench_on_warm"
    off_cold_uids = [f"bench_off_cold_{i}" for i in range(runs)]
    on_cold_uids = [f"bench_on_cold_{i}" for i in range(runs)]
    
    all_uids = [off_warm_uid, on_warm_uid] + off_cold_uids + on_cold_uids
    
    print(f'Creating {len(all_uids)} isolated benchmark users (for pure Cold Start simulation)...')
    for uid in all_uids:
        # Create User
        session.run("CREATE (:Users {id: $uid})", uid=uid)
        # Create Tweets (Targets)
        if tweets > 0:
            session.run("""
                MATCH (u:Users {id: $uid})
                UNWIND range(1, $n) AS i
                CREATE (u)-[:Posts]->(:Tweets {id: $uid + '_tweet_' + toString(i)})
            """, uid=uid, n=tweets)
        # Create Follows (Noise)
        if follows > 0:
            session.run("""
                MATCH (u:Users {id: $uid})
                UNWIND range(1, $n) AS i
                CREATE (u)-[:Follows]->(:Users {id: $uid + '_followee_' + toString(i)})
            """, uid=uid, n=follows)
            
    print('Setup complete.\n')
    return off_warm_uid, on_warm_uid, off_cold_uids, on_cold_uids

def execute_query(session, uid, index_enabled):
    """Runs the 1-hop query to fetch tweets out of noise."""
    if index_enabled == 'false':
        # INDEX OFF: Force scanning all outgoing edges and check node labels
        query = """
        PROFILE
        MATCH (u:Users {id: $uid})-[r]->(n)
        WHERE 'Tweets' IN labels(n)
        RETURN count(n) AS count
        """
    else:
        # INDEX ON: Traverse only the specific relationship type
        query = """
        PROFILE
        MATCH (u:Users {id: $uid})-[:Posts]->(n:Tweets)
        RETURN count(n) AS count
        """
        
    t0 = time.perf_counter()
    result = session.run(query, uid=uid)

    record = result.single()
    tweet_count = record["count"] if record else 0

    summary = result.consume()
    elapsed_ms = (time.perf_counter() - t0) * 1000
    
    # We extract DB Hits to map to Jaseci's l1_after metric
    db_hits = extract_db_hits(summary.profile) if summary.profile else 0
    
    
    return elapsed_ms, tweet_count, db_hits

def run_mode(session, label, index_enabled, runs, warm_uid, cold_uids):
    # --- WARM Runs ---
    print(f'=== {label} WARM ({runs} runs) ===')
    # Warm up first
    execute_query(session, warm_uid, index_enabled)
    
    warm_times = []
    for i in range(runs):
        elapsed_ms, tweet_count, db_hits = execute_query(session, warm_uid, index_enabled)
        warm_times.append(elapsed_ms)
        print(f'  Run {i+1}: {elapsed_ms:.3f}ms  (tweets={tweet_count}, dbHits={db_hits})')

    # --- COLD Runs ---
    print(f'=== {label} COLD ({runs} runs) ===')
    cold_times = []
    for i in range(runs):
        # Use a fresh, unqueried user each time for true Cold Start
        uid = cold_uids[i]
        elapsed_ms, tweet_count, db_hits = execute_query(session, uid, index_enabled)
        cold_times.append(elapsed_ms)
        print(f'  Run {i+1}: {elapsed_ms:.3f}ms  (tweets={tweet_count}, dbHits={db_hits})')
    print()
    
    return warm_times, cold_times

def main():
    driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
    
    with driver.session() as session:
        off_warm_uid, on_warm_uid, off_cold_uids, on_cold_uids = setup_environment(
            session, args.runs, args.follows, args.tweets
        )
        
        off_warm, off_cold = run_mode(session, 'INDEX OFF', 'false', args.runs, off_warm_uid, off_cold_uids)
        on_warm, on_cold = run_mode(session, 'INDEX ON', 'true', args.runs, on_warm_uid, on_cold_uids)

        print('=' * 60)
        print(f'RESULTS (fan-out={total_edges}, selectivity={selectivity:.1f}%)')
        print('=' * 60)

        def s(times):
            return f'mean={statistics.mean(times):.3f}ms  med={statistics.median(times):.3f}ms  min={min(times):.3f}ms'

        print(f'OFF warm:  {s(off_warm)}')
        print(f'OFF cold:  {s(off_cold)}')
        print(f'ON  warm:  {s(on_warm)}')
        print(f'ON  cold:  {s(on_cold)}')

        off_cold_med = statistics.median(off_cold)
        on_cold_med = statistics.median(on_cold)
        
        if on_cold_med > 0:
            ratio = off_cold_med / on_cold_med
            print(f'\nCold start: INDEX ON is {ratio:.2f}x vs OFF')

    driver.close()

if __name__ == "__main__":
    main()