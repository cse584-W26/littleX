import argparse
import json
import requests
from urllib.parse import urljoin
import time
import psutil

parser = argparse.ArgumentParser(
    prog='LittleX Benchmark',
    description='Creates large benchmarks for LittleX'
)

# NOTE SET DATABASE_PATH
parser.add_argument('-u', '--url', default='http://localhost:8000', help='The base url of the backend server. Assumes http://localhost:8000')

# 1000000 NS in 1 ms
NS_TO_MS = 1000000

# convienence class that handles auth and base url
class LittleXSession(requests.Session):
    def __init__(self, base_url, *args, **kwargs):
        super(LittleXSession, self).__init__(*args, **kwargs)
        self.base_url = base_url
    
    def add_bearer_token(self, bearer):
        self.headers.update({'Authorization': f'Bearer {bearer}'})
    
    def request(self, method, url, **kwargs):
        modified_url = urljoin(self.base_url, url)

        for attempt in range(5):
            try:
                r = super(LittleXSession, self).request(method, modified_url, **kwargs)
                break
            except (requests.ConnectionError, requests.exceptions.ChunkedEncodingError):
                if attempt < 4:
                    time.sleep(3 * (attempt + 1))
                else:
                    raise

        # raise any errors if there are any
        try:
            r.raise_for_status()
        except requests.HTTPError as e:
            print(f'URL: {r.url}')
            print(f'Request Data: {r.request.body}')
            print(f'Response Data: {r.text}')
            raise e

        return r

class LittleXAPI():
    def __init__(self, base_url: str):
        self.session = LittleXSession(base_url)
    
    # creates a user, logs in, sets username
    # returns jaseci user id
    def create_user(self, email: str, password: str, username: str = None, bio: str = 'Example Bio'):
        if username is None:
            username = email
        try:
            self.session.post('/user/register', json={
                'username': email,
                'password': password
            })
        except requests.HTTPError as e:
            print('Error when creating user. Might already exist. Did you clear the DB before running?')
            raise e
        
        self.authenticate_user(email, password)
        r = self.setup_profile(username, bio)
        jaseci_user_id = r.json()['data']['reports'][0]['id']
        
        return jaseci_user_id
    
    # logs in and sets the bearer token in the session
    def authenticate_user(self, username: str, password: str):
        r = self.session.post('/user/login', json={
            'username': username,
            'password': password
        })
        
        try:
            token = r.json()['data']['token']
        except KeyError as e:
            print(f'Could not find token in json: {r.json()}')
            raise e
        self.current_token = token
        self.session.add_bearer_token(token)
    
    def setup_profile(self, username: str, bio: str):
        return self.session.post('/walker/setup_profile', json={
            'username': username,
            'bio': bio
        })
        
    # creates post for the currently logged in user
    def create_tweet(self, post: str):
        r = self.session.post('/walker/create_tweet', json={
            'content': post
        })
        
        # return tweet id
        return r.json()['data']['reports'][0]['id']
    
    def like_tweet(self, tweet_id: str):
        return self.session.post(f'/walker/like_tweet', json={
            'tweet_id': tweet_id
        })
    
    def comment_tweet(self, tweet_id: str, content: str):
        return self.session.post('/walker/add_comment', json={
            'tweet_id': tweet_id,
            'content': content
        })
    
    def load_feed(self, search_query = ""):
        return self.session.post('/walker/load_feed', json={'search_query': search_query})

    def load_own_tweets(self):
        return self.session.post('/walker/load_own_tweets', json={})
    
    def follow_user(self, target_id: str):
        return self.session.post('/walker/follow_user', json={
            'target_id': target_id
        })
    
    def import_data(self, data):
        return self.session.post('/walker/import_data', json={
            'data': data
        })

    def clear_data(self):
        return self.session.post('/walker/clear_data', data=json.dumps({}))

    def clear_cache(self):
        return self.session.post('/walker/clear_cache', data=json.dumps({}))

    def get_profile(self):
        return self.session.post('/walker/get_profile', json={})

    def get_trending(self):
        return self.session.post('/walker/get_trending', json={})

    def get_channels(self):
        return self.session.post('/walker/get_channels', json={})

    def get_channel_detail(self, channel_id: str):
        return self.session.post('/walker/get_channel_detail', json={
            'channel_id': channel_id
        })

    def create_channel(self, name: str, description: str = ''):
        r = self.session.post('/walker/create_channel', json={
            'name': name,
            'description': description
        })
        return r.json()['data']['reports'][0]['id']

    def create_channel_tweet(self, channel_id: str, content: str):
        r = self.session.post('/walker/create_channel_tweet', json={
            'channel_id': channel_id,
            'content': content
        })
        return r.json()['data']['reports'][0]['id']

    def delete_tweet(self, tweet_id: str):
        return self.session.post('/walker/delete_tweet', json={
            'tweet_id': tweet_id
        })

    def bench_pushdown(self, operation, target_id='', clear_before=False, index_enabled=''):
        r = self.session.post('/walker/bench_pushdown', data=json.dumps({
            'operation': operation,
            'target_id': target_id,
            'clear_before': clear_before,
            'index_enabled': index_enabled,
        }))
        return r.json()['data']['reports'][0]

    def bench_feed(self, clear_before=False, index_enabled=''):
        r = self.session.post('/walker/bench_feed', data=json.dumps({
            'clear_before': clear_before,
            'index_enabled': index_enabled
        }))
        return r.json()['data']['reports'][0]

    def load_feed_with_search(self, search_query: str):
        return self.session.post('/walker/load_feed', json={
            'search_query': search_query
        })

class Timer():
    def __init__(self, operation: str = "Operation"):
        self.start = None
        self.operation = operation

    def __enter__(self):
        self.start = time.time_ns()
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        diff = (time.time_ns() - self.start) // NS_TO_MS
        
        print(f'{self.operation} took {diff} ms')

# Context manager to track memory usage of the backend server during an operation
class BackendMemoryTracker():
    def __init__(self, operation: str = "Operation", port: int = 8000):
        self.operation = operation
        self.port = port
        self.pid = self._find_pid_by_port(port)
        self.mem_before = 0

    def _find_pid_by_port(self, port):
        """Attempt to find the PID of the process listening on the given port using psutil."""
        try:
            for conn in psutil.net_connections(kind='inet'):
                if conn.laddr.port == port and conn.status == 'LISTEN':
                    return conn.pid
        except psutil.AccessDenied:
            print(f"Warning: Access denied when scanning ports. Cannot track backend memory.")
        return None

    def _get_process_memory_mb(self):
        """Attempt to get the RSS memory usage of the process with the given PID (in MB)."""
        if not self.pid:
            return 0
        try:
            process = psutil.Process(self.pid)
            return process.memory_info().rss / (1024 * 1024)
        except psutil.NoSuchProcess:
            print(f"Warning: Process {self.pid} not found.")
            return 0

    def __enter__(self):
        if self.pid:
            self.mem_before = self._get_process_memory_mb()
        else:
            print(f"[{self.operation}] ⚠️ Cannot track memory: Jac server (Port {self.port}) not found.")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.pid:
            mem_after = self._get_process_memory_mb()
            diff = mem_after - self.mem_before
            print(f"[{self.operation}] Backend Memory: {mem_after:.2f} MB (Diff: {diff:+.2f} MB)")

if __name__ == "__main__":
    print('Don\'t run this directly.')