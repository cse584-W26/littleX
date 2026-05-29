from core import parser, LittleXAPI, Timer

parser.add_argument('-n', '--tweet-count', default=1000, type=int, help='Number of tweets to like')
parser.add_argument('--cold-start', action='store_true', help='Clear caches before timed operations')
parser.description = 'Generates n tweets to like'

args = parser.parse_args()

api = LittleXAPI(args.url)
PASSWORD = 'testte'

tweet_id = None

tweet_ids = []

username = f'poster@user.com'
api.create_user(username, PASSWORD)

for index in range(0, args.tweet_count):
    tweet_id = api.create_tweet(f'THE TWEET')
    tweet_ids.append(tweet_id)

username = f'liker@user.com'
api.create_user(username, PASSWORD)

if args.cold_start:
    print('Clearing caches for cold-start measurement...')
    api.clear_cache()

with Timer(f"Like {args.tweet_count} Tweets"):
    for tweet_id in tweet_ids:
        api.like_tweet(tweet_id)