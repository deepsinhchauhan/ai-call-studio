import os
"""Read schema and aggregate health only; credentials stay in the remote process."""
import importlib.metadata
import json
import pathlib
import urllib.request
import pymysql
from dotenv import dotenv_values

root = pathlib.Path(os.environ.get('CALL_STUDIO_ROOT','/srv/call-studio'))
env = dotenv_values(root / '.env')
connection = pymysql.connect(host='127.0.0.1', port=3307, user='callstudio_app',
                             password=env['DB_PASSWORD'], database='callstudio',
                             connect_timeout=4, read_timeout=5)
result = {'schema': {}, 'counts': {}, 'health': {}, 'packages': {}}
try:
    with connection.cursor() as cursor:
        for table in ('calls', 'transcripts', 'settings'):
            cursor.execute('SHOW CREATE TABLE `' + table + '`')
            result['schema'][table] = cursor.fetchone()[1]
        cursor.execute('SELECT status, COUNT(*) FROM calls GROUP BY status')
        result['counts']['calls'] = cursor.fetchall()
        cursor.execute('SELECT summary_status, COUNT(*) FROM calls GROUP BY summary_status')
        result['counts']['summaries'] = cursor.fetchall()
finally:
    connection.close()
for route, token in [('/', None), ('/api/settings', None), ('/internal/calls', None),
                     ('/api/settings', env['ADMIN_PASSWORD'])]:
    req = urllib.request.Request('http://127.0.0.1:8765' + route,
                                 headers={'Authorization': 'Bearer ' + token} if token else {})
    label = route + (' authenticated' if token else ' unauthenticated')
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            result['health'][label] = {'status': response.status}
    except urllib.error.HTTPError as exc:
        result['health'][label] = {'status': exc.code}
for package in ('fastapi', 'uvicorn', 'pymysql', 'google-genai', 'python-dotenv'):
    result['packages'][package] = importlib.metadata.version(package)
print(json.dumps(result, indent=2))
