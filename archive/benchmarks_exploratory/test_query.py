import argparse
from benchmark.core import LittleXAPI, Timer, BackendMemoryTracker 


parser = argparse.ArgumentParser(description='Test LittleX Query Performance')
parser.add_argument('-u', '--url', default='http://localhost:8000', help='Backend URL')
parser.add_argument('--email', required=True, help='User email to login and test')
parser.add_argument('--password', default='testte', help='User password')
args = parser.parse_args()

api = LittleXAPI(args.url)
print(f"Logging in as {args.email}...")
# Login to get the token for subsequent API calls
api.authenticate_user(args.email, args.password) 

# Workload testing
TWEET_COUNT = 500
print(f"generate {TWEET_COUNT} tweets for testing account...")

with Timer(f"Generate {TWEET_COUNT} Tweets"):
    for i in range(TWEET_COUNT):
        content = f"Benchmark test tweet No.{i}: " + "A" * 100 
        api.create_tweet(content)

print("\n--- Testing Load Feed Performance and Memory Usage ---")

with Timer("Load Feed Latency"):
    with BackendMemoryTracker("Load Feed Memory"):
        feed_data = api.load_feed()

tweets_received = len(feed_data.json()['data']['reports'][0])
print(f"Successfully loaded {tweets_received} tweets in the feed.")



# --- Experiment B: Reading with Filter ---
# Goal: Filter out only "1 tweet" from the 500 tweets
"""filter_params = {"content_filter": "No.499"} 

with Timer("Filtered Feed Latency"):
    with BackendMemoryTracker("Filtered Feed Memory"):
        # Call the API to load the feed with the specified filter parameters(filter push-down)
        api.load_feed_with_filter(filter_params)

print("--- Benchmark Finished ---\n")"""