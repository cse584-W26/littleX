import json
import time
from neo4j import GraphDatabase

URI = "bolt://localhost:7687"
DATASET_PATH = "../little_x_dataset.json"

def setup_database():
    driver = GraphDatabase.driver(URI)
    
    with driver.session() as session:
        print("🏗️ [Env Setup] Building Topology Indices (Constraints) for Users and Tweets...")
        session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (u:Users) REQUIRE u.id IS UNIQUE")
        session.run("CREATE CONSTRAINT IF NOT EXISTS FOR (t:Tweets) REQUIRE t.id IS UNIQUE")
        
        print("🧹 [Env Setup] Clearing old data to ensure a clean testing environment...")
        session.run("MATCH (n) DETACH DELETE n")

        print(f"📦 Loading and parsing {DATASET_PATH} ...")
        # JSON parsing is usually excluded from DB benchmark time
        with open(DATASET_PATH, 'r') as f:
            dataset = json.load(f)
            
        nodes = dataset.get('nodes', {})
        edges = dataset.get('edges', {})

        total_start_time = time.time()

        # ==========================================
        # PHASE 1: User Creation
        # ==========================================
        print("\n⏳ Starting Phase 1: User Creation...")
        user_start_time = time.time()

        users_data = nodes.get('users', [])
        if users_data:
            print(f"  -> Importing {len(users_data)} Users in batch...")
            session.run("""
                UNWIND $users_list AS user
                MERGE (u:Users {id: user.id})
            """, users_list=users_data)
            
        user_elapsed = time.time() - user_start_time

        # ==========================================
        # PHASE 2: Data Import (Tweets & Relationships)
        # ==========================================
        print("\n⏳ Starting Phase 2: Data Import (Tweets & Edges)...")
        data_start_time = time.time()

        tweets_data = nodes.get('tweets', [])
        if tweets_data:
            print(f"  -> Importing {len(tweets_data)} Tweets in batch...")
            session.run("""
                UNWIND $tweets_list AS tweet
                MERGE (t:Tweets {id: tweet.id})
            """, tweets_list=tweets_data)
            
        follows_data = edges.get('follows', [])
        if follows_data:
            print(f"  -> Creating {len(follows_data)} Follows relationships in batch...")
            session.run("""
                UNWIND $follows_list AS follow
                MATCH (follower:Users {id: follow.follower_id})
                MATCH (followee:Users {id: follow.followee_id})
                MERGE (follower)-[:Follows]->(followee)
            """, follows_list=follows_data)

        posts_data = edges.get('posts', [])
        if posts_data:
            print(f"  -> Creating {len(posts_data)} Posts relationships in batch...")
            session.run("""
                UNWIND $posts_list AS post
                MATCH (u:Users {id: post.author_id})
                MATCH (t:Tweets {id: post.tweet_id})
                MERGE (u)-[:Posts]->(t)
            """, posts_list=posts_data)

        reposts_data = edges.get('reposts', [])
        if reposts_data:
            print(f"  -> Creating {len(reposts_data)} Reposts relationships in batch...")
            session.run("""
                UNWIND $reposts_list AS repost
                MATCH (u:Users {id: repost.retweeter_id})
                MATCH (t:Tweets {id: repost.original_tweet_id})
                MERGE (u)-[:Reposts]->(t)
            """, reposts_list=reposts_data)
                
        data_elapsed = time.time() - data_start_time
        total_elapsed = time.time() - total_start_time

        # ==========================================
        # Benchmark Report
        # ==========================================
        print("\n--- Performance Benchmark Report ---")
        print(f"User Creation Time : {user_elapsed:.3f} seconds")
        print(f"Data Import Time   : {data_elapsed:.3f} seconds")
        print(f"Total DB Setup Time: {total_elapsed:.3f} seconds")
        print("----------------------------------------\n")

    driver.close()

if __name__ == "__main__":
    setup_database()