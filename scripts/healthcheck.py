"""Authenticated loopback health check. Prints status only, never settings/secrets."""
import json
import os
from pathlib import Path
import urllib.error
import urllib.request
from dotenv import load_dotenv


def status(path, token=None):
    req=urllib.request.Request('http://127.0.0.1:8765'+path,
        headers={'Authorization':'Bearer '+token} if token else {})
    try:
        with urllib.request.urlopen(req,timeout=5) as response:return response.status
    except urllib.error.HTTPError as exc:return exc.code


def check():
    root=Path(__file__).resolve().parent.parent
    load_dotenv(root/os.getenv('CALL_STUDIO_ENV_FILE','.env'))
    result={'dashboard':status('/'),'anonymous_api':status('/api/settings'),
        'authenticated_api':status('/api/settings',os.environ['ADMIN_PASSWORD']),
        'javascript':status('/app.js'),'state_script':status('/call-state.js'),
        'views':status('/views.js'),'templates_script':status('/templates.js'),'templates_api':status('/api/templates',os.environ['ADMIN_PASSWORD']),'stylesheet':status('/styles.css'),
        'engine_ui':status('/engine-settings.js'),'engine_api':status('/api/engine',os.environ['ADMIN_PASSWORD']),
        'font':status('/fonts/ibm-plex-sans-400.ttf')}
    if result!={'dashboard':200,'anonymous_api':401,'authenticated_api':200,'javascript':200,'state_script':200,
                'views':200,'templates_script':200,'templates_api':200,'stylesheet':200,'font':200,'engine_ui':200,'engine_api':200}:
        raise RuntimeError('Call Studio health check failed: '+json.dumps(result))
    return result


if __name__=='__main__':print(json.dumps(check()))
