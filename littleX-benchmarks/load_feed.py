# DEPENDS ON import_data being run
from benchmark.core import parser, LittleXAPI, Timer
import json
import pathlib

parser.add_argument('-n', type=int, help='Number of users to load feed for')
parser.add_argument('-i', '--input', type=pathlib.Path, help='Dataset to work from')

args = parser.parse_args()

api = LittleXAPI(args.url)
PASSWORD = 'testte'

with open(args.input, 'r') as f:
    data = json.load(f)

users = [u['email'] for u in data['nodes']['users']][:args.n]

with Timer(f'Load feeds for {args.n} users'):
    for user in users:
        api.authenticate_user(user, PASSWORD)
        api.load_feed()
