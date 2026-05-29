from core import parser, LittleXAPI
import requests
import json

parser.description = 'Clears all data (profiles, tweets, channels, users) from LittleX'
parser.add_argument('--admin-user', default='admin', help='Admin username (default: admin)')
parser.add_argument('--admin-pass', default='changeme', help='Admin password (default: changeme)')
args = parser.parse_args()

base_url = args.url

# Step 1: Clear graph data via walker
api = LittleXAPI(base_url)
r = api.clear_data()
print(f'Graph clear: {r.json().get("data", {}).get("reports", [])}')

# Step 2: Login as admin and delete all users
session = requests.Session()
r = session.post(f'{base_url}/admin/login', data=json.dumps({
    'username': args.admin_user,
    'password': args.admin_pass
}))
if r.status_code != 200:
    print(f'Admin login failed ({r.status_code}): {r.text}')
    print('Try --admin-pass <password>')
    exit(1)

token = r.json()['data']['token']
session.headers.update({'Authorization': f'Bearer {token}'})

# List all users
r = session.get(f'{base_url}/admin/users', params={'limit': 10000, 'offset': 0})
users = r.json().get('data', [])
print(f'Found {len(users)} users to delete')

deleted = 0
skipped = 0
for user in users:
    username = user['username'] if isinstance(user, dict) else str(user)
    r = session.delete(f'{base_url}/admin/users/{username}')
    if r.status_code == 200:
        deleted += 1
    else:
        skipped += 1

print(f'Deleted {deleted} users, skipped {skipped} (admin)')
print('Clear complete.')
