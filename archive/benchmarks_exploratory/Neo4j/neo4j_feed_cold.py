"""Cold-start vs warm-cache benchmark for Neo4j load_feed.

Measures the performance difference of 2-Hop queries
(Users -> Follows -> Users -> Posts -> Tweets) with:
  - WARM: Same user queried repeatedly (Page Cache & Query Plan Cache hit)
  - COLD: Different, previously unqueried users (Forces Disk I/O)

Usage:
    python neo4j_feed_cold.py -u bolt://localhost:7687 -r 10
"""

import argparse
import time
import statistics
from neo4j import GraphDatabase

parser = argparse.ArgumentParser(description='Strict Cold vs Warm benchmark for Neo4j')
parser.add_argument('-u', '--uri', default='bolt://localhost:7687', help='Neo4j URI')
parser.add_argument('--user', default='neo4j', help='Neo4j username')
parser.add_argument('--password', default='neo4j', help='Neo4j password')
parser.add_argument('-r', '--runs', default=10, type=int, help='Number of users to test')
args = parser.parse_args()

def run_load_feed(session, uid):
    query = """
    MATCH (u:Users {id: $uid})-[:Follows]->(friend:Users)-[:Posts]->(t:Tweets)
    RETURN friend.id AS author_id, t.id AS tweet_id
    ORDER BY t.id DESC
    LIMIT 10
    """
    session.run(query, uid=uid).consume()

def summarize(label, times):
    avg = statistics.mean(times)
    med = statistics.median(times)
    mn = min(times)
    mx = max(times)
    std = statistics.stdev(times) if len(times) > 1 else 0.0
    print(f'{label}:')
    print(f'  Mean:   {avg:.2f} ms')
    print(f'  Median: {med:.2f} ms')
    print(f'  Min:    {mn:.2f} ms')
    print(f'  Max:    {mx:.2f} ms')
    print(f'  StdDev: {std:.2f} ms')
    return avg

def main():
    driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
    
    test_users = [f"user_{3000 + i}" for i in range(args.runs)]
    
    with driver.session() as session:
        print('Connecting to Neo4j...')
        
        # --- COLD START runs ---
        print(f'\n=== COLD START ({args.runs} runs) ===')
        cold_times = []
        for uid in test_users:
            t0 = time.perf_counter()
            run_load_feed(session, uid)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            cold_times.append(elapsed_ms)
            print(f'  COLD: {elapsed_ms:.2f} ms (Target: {uid})')

        # --- WARM CACHE runs ---
        print(f'\n=== WARM CACHE ({args.runs} runs) ===')
        warm_times = []
        for uid in test_users:
            t0 = time.perf_counter()
            run_load_feed(session, uid)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            warm_times.append(elapsed_ms)
            print(f'  WARM: {elapsed_ms:.2f} ms (Target: {uid})')

        # --- Results ---
        print('\n' + '=' * 50)
        print('RESULTS')
        print('=' * 50)

        cold_avg = summarize('COLD (First touch)', cold_times)
        warm_avg = summarize('WARM (Cached hit)', warm_times)

        if warm_avg > 0:
            overhead = ((cold_avg - warm_avg) / warm_avg) * 100
            speedup = cold_avg / warm_avg if warm_avg > 0 else float('inf')
            print(f'\nCold-start overhead: {overhead:.1f}%')
            print(f'Warm speedup factor: {speedup:.2f}x')

    driver.close()

if __name__ == "__main__":
    main()