from core import parser, LittleXAPI, Timer
import json
import pathlib

parser.add_argument('-i', '--input', type=pathlib.Path, help='Dataset to import')
parser.add_argument('-n', '--user-limit', type=int, help='Only import n users')
parser.description = 'Imports a dataset into LittleX'
args = parser.parse_args()

api = LittleXAPI(args.url)
PASSWORD = 'testte'

with open(args.input, 'r') as f:
    data = json.load(f)
    
users = {}
userCount = len(data['nodes']['users'])
if args.user_limit:
    userCount = min(userCount, args.user_limit)

for idx in range(0, userCount):
    user = data['nodes']['users'][idx]
    users[user['id']] = user

tweets = {tweet['id']: tweet for tweet in data['nodes']['tweets']}

for post in data['edges']['posts']:
    tweet_id = post['tweet_id']
    author_id = post['author_id']

    # Skip if author not included
    if author_id not in users:
        continue
        
    adjusted_tweet = tweets[tweet_id]
    adjusted_tweet['timestamp'] = post['timestamp']
    
    if 'tweets' not in users[author_id]:
        users[author_id]['tweets'] = [adjusted_tweet]
    else:
        users[author_id]['tweets'].append(adjusted_tweet)

for post in data['edges']['follows']:
    follower_id = post['follower_id']
    followee_id = post['followee_id']
    
    # Skip if either not included
    if follower_id not in users or followee_id not in users:
        continue

    if 'following' not in users[follower_id]:
        users[follower_id]['following'] = [followee_id]
    else:
        users[follower_id]['following'].append(followee_id)

divisor = userCount / 10
with Timer(f'Create {userCount} users via API'):
    for idx, user in enumerate(users.values()):
        bio = f'{user['age']} from {user['location']}'
        jaseci_user_id = api.create_user(user['email'], PASSWORD, user['name'], bio)
        users[user['id']]['jaseci_user_id'] = jaseci_user_id
        
        if (idx + 1) % divisor == 0:
            print(f'Created {idx + 1} of {userCount} users')

# transform all following ids to jaseci ids
for user_id in users.keys():
    transformed_ids = []
    
    if 'tweets' not in users[user_id]:
        users[user_id]['tweets'] = []
    
    if 'following' not in users[user_id]:
        users[user_id]['following'] = []
        continue

    for following in users[user_id]['following']:
        transformed_ids.append(users[following]['jaseci_user_id'])
    
    users[user_id]['following'] = transformed_ids
    
api.create_user('viewer@viewer.net', PASSWORD, 'Viewer', 'Viewing Account')
print(f'Created account Viewer that follows all {userCount} users.\nBearer token: {api.current_token}')

import_data = {user['name']: user for user in users.values()}

with Timer('Import tweets, likes, and follows via walker'):
    api.import_data(import_data)