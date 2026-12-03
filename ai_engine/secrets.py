"""Write-only dashboard credentials; no secrets enter settings, history or releases."""
import json
import os
from pathlib import Path
import tempfile
import threading

_STORE_LOCK=threading.Lock()


def secret_path():
    return Path(os.getenv('LLM_SECRET_FILE', str(Path(__file__).resolve().parent.parent/'.secrets/llm.json')))


def read_key(profile, base_url=''):
    try:
        item=json.loads(secret_path().read_text(encoding='utf-8')).get(profile, {})
        if item.get('base_url')==base_url.rstrip('/') and item.get('key'):
            return item['key']
    except FileNotFoundError:
        pass
    if profile == 'groq' and base_url.rstrip('/')=='https://api.groq.com/openai/v1':
        return os.getenv('GROQ_API_KEY','')
    if profile == 'gemini' and base_url.rstrip('/')=='https://generativelanguage.googleapis.com':
        return os.getenv('GEMINI_API_KEY','')
    return ''


def store_key(profile, value, base_url):
    with _STORE_LOCK:
        return _store_key(profile,value,base_url)


def _store_key(profile, value, base_url):
    path = secret_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    values = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if value:
        values[profile] = {'key':value,'base_url':base_url.rstrip('/')}
    else:
        values.pop(profile, None)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix='.llm-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            out.write(json.dumps(values))
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temp, 0o600)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
