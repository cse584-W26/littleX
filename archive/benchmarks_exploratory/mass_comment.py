from core import parser, LittleXAPI, Timer

parser.add_argument('-n', '--user-count', default=1000, type=int, help='Number of users to comment')
parser.add_argument('--cold-start', action='store_true', help='Clear caches before timed operations')
parser.description = 'Generates n users to comment on tweet'

args = parser.parse_args()

api = LittleXAPI(args.url)
PASSWORD = 'testte'

tweet_id = None

for user_index in range(0, args.user_count):
    username = f'{user_index}@user.com'
    api.create_user(username, PASSWORD)

    if user_index == 0:
        tweet_id = api.create_tweet(f'THE TWEET')

    if args.cold_start and user_index > 0:
        api.clear_cache()

    api.comment_tweet(tweet_id, f'me, user {user_index} thinks this is a cool tweet')

print(f'{args.user_count} Users commented on tweet (id: {tweet_id})')