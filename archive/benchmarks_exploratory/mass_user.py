from core import parser, LittleXAPI, Timer

parser.add_argument('-n', '--user-count', default=1000, type=int, help='Number of Users to Create')
parser.add_argument('--cold-start', action='store_true', help='Clear caches before timed operations')
parser.description = 'Generates n users with 5 tweets each'

args = parser.parse_args()

api = LittleXAPI(args.url)
PASSWORD = 'testte'


for user_index in range(0, args.user_count):
    username = f'{user_index}@user.com'
    api.create_user(username, PASSWORD)

    for i in range(0, 5):
        api.create_tweet(f'Tweet {i}')

print(f'{args.user_count} Users Created')

if args.cold_start:
    print('Clearing caches for cold-start measurement...')
    api.clear_cache()

with Timer("Load User Tweets"):
    api.load_feed()