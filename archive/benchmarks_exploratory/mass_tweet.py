from core import parser, LittleXAPI

parser.add_argument('-n', '--tweet-count', default=1000, type=int, help='Number of Tweets to Run')
parser.description = 'Generates n tweets for a single user'

args = parser.parse_args()

api = LittleXAPI(args.url)

USERNAME = 'user@user.com'
PASSWORD = 'testte'

api.create_user(USERNAME, PASSWORD)

for i in range(0, args.tweet_count):
    api.create_tweet(f'Tweet {i}')

print(f'{args.tweet_count} Tweets Created')