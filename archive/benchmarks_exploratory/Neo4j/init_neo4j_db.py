import json
import time
from neo4j import GraphDatabase

URI = "bolt://localhost:7687"
DATASET_PATH = "../little_x_dataset.json"

def setup_database():
    driver = GraphDatabase.driver(URI)
    
    with driver.session() as session:
        print("[Env Setup] Building Topology Indices (Constraints) for Users and Tweets...")
        session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (u:Users) REQUIRE u.id IS UNIQUE")
        session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (t:Tweets) REQUIRE t.id IS UNIQUE")
        
        print("[Env Setup] Clearing old data to ensure a clean testing environment...")
        session.run("MATCH (n) DETACH DELETE n")

        print(f"Loading and parsing {DATASET_PATH} ...")
        start_time = time.time()
        
        with open(DATASET_PATH, 'r') as f:
            dataset = json.load(f)
            
        nodes = dataset.get('nodes', {})
        edges = dataset.get('edges', {})

        # 1. Create Users nodes
        users_data = nodes.get('users', [])
        print(f"  -> Preparing to import {len(users_data)} Users...")
        for user in users_data:
            session.run("""
                MERGE (u:Users {id: $uid})
            """, uid=user['id'])
            
        # 2. Create Tweets nodes
        tweets_data = nodes.get('tweets', [])
        print(f"  -> Preparing to import {len(tweets_data)} Tweets...")
        for tweet in tweets_data:
            session.run("""
                MERGE (t:Tweets {id: $tid})
            """, tid=tweet['id'])
            
        # 3. Create Follows relationships
        follows_data = edges.get('follows', [])
        print(f"  -> Preparing to create {len(follows_data)} Follows relationships...")
        for follow in follows_data:
            session.run("""
                MATCH (follower:Users {id: $follower_id})
                MATCH (followee:Users {id: $followee_id})
                MERGE (follower)-[:Follows]->(followee)
            """, follower_id=follow['follower_id'], followee_id=follow['followee_id'])

        # 4. Create Posts relationships
        posts_data = edges.get('posts', [])
        print(f"  -> Preparing to create {len(posts_data)} Posts relationships...")
        for post in posts_data:
            session.run("""
                MATCH (u:Users {id: $author_id})
                MATCH (t:Tweets {id: $tweet_id})
                MERGE (u)-[:Posts]->(t)
            """, author_id=post['author_id'], tweet_id=post['tweet_id'])

        # 5. Create Reposts relationships
        reposts_data = edges.get('reposts', [])
        print(f"  -> Preparing to create {len(reposts_data)} Reposts relationships...")
        for repost in reposts_data:
            session.run("""
                MATCH (u:Users {id: $retweeter_id})
                MATCH (t:Tweets {id: $original_tweet_id})
                MERGE (u)-[:Reposts]->(t)
            """, retweeter_id=repost['retweeter_id'], original_tweet_id=repost['original_tweet_id'])
                
        elapsed = time.time() - start_time
        print(f"✅ Database setup and data import completed in {elapsed:.2f} seconds.")

    driver.close()

if __name__ == "__main__":
    setup_database()