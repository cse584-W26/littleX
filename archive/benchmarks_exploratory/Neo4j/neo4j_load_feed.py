import time
from neo4j import GraphDatabase

URI = "bolt://localhost:7687"
USER = "neo4j"
PASSWORD = "password"

def test_load_feeds():
    driver = GraphDatabase.driver(URI)
    with driver.session() as session:
        start_time = time.perf_counter()
        
        for i in range(20):
            uid = f'user_{i}'
            session.run("""
            MATCH (u:Users {id: $uid})-[:Follows]->(friend:Users)-[:Posts]->(t:Tweets) 
            RETURN friend.id AS author_id, t.id AS tweet_id
            ORDER BY t.id DESC 
            LIMIT 10
            """, uid=uid)
            
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        print(f"Neo4j: Load Feeds for 20 users took {elapsed_ms:.0f} ms")
        
    driver.close()

if __name__ == "__main__":
    test_load_feeds()