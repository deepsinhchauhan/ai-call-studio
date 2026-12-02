import os
"""Read-only VPS inventory; run over the saved SSH session, never as root.

Does not read secrets, transcripts or phone numbers. Does not restart services.
"""
import hashlib
import json
import pathlib
import subprocess

ROOT = pathlib.Path(os.environ.get('CALL_STUDIO_ROOT','/srv/call-studio'))
FILES = ['README.md', 'backend/app.py', 'backend/requirements.txt', 'web/out/index.html',
         'bridge_hooks.py', 'live_gemini_studio.py', 'patch_bridge.py',
         'setup.sh', 'start_api.sh', 'start_bridge.sh', '../live_gemini.py']


def run(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=15)
    return {'code': result.returncode, 'output': result.stdout.strip()}


def config(path, sections=None, allowed=None):
    """Only allowlisted dialplan/transport directives, never credential sections."""
    result = []
    section = None
    try:
        try:
            content = pathlib.Path(path).read_text()
        except PermissionError:
            result_read = subprocess.run(['sudo', '-n', 'cat', path], capture_output=True, text=True, timeout=10)
            if result_read.returncode:
                return 'PermissionError (non-interactive sudo unavailable)'
            content = result_read.stdout
        for line in content.splitlines():
            clean = line.strip()
            if clean.startswith('['):
                section = clean.split(']', 1)[0][1:]
                if sections is None or section in sections:
                    result.append(clean)
            elif section and (sections is None or section in sections):
                name = clean.split('=', 1)[0].strip()
                if allowed is None or name in allowed:
                    if clean and not clean.startswith((';', '#')):
                        result.append(clean)
    except (PermissionError, FileNotFoundError) as exc:
        return type(exc).__name__
    return result


data = {
    'host': run(['hostname']),
    'resources': run(['free', '-m']),
    'cpus': run(['nproc']),
    'python': run(['python3', '--version']),
    'asterisk': run(['asterisk', '-V']),
    'services': run(['systemctl', 'is-active', 'call-studio-api', 'call-studio-bridge', 'gemini-voice']),
    'enabled': run(['systemctl', 'is-enabled', 'call-studio-api', 'call-studio-bridge', 'gemini-voice']),
    'service_paths': run(['systemctl', 'show', 'call-studio-api', 'call-studio-bridge',
                          '-p', 'FragmentPath', '-p', 'ExecStart', '-p', 'User', '-p', 'WorkingDirectory',
                          '-p', 'EnvironmentFiles', '-p', 'Requires', '-p', 'After']),
    'listeners': run(['ss', '-lnt']),
    'hashes': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
               for name in FILES if (ROOT / name).is_file()},
    'dialplan': config('/etc/asterisk/extensions.conf', sections={
        'vsa-test', 'vsa-header', 'vsa-ari-test', 'android-inbound', 'vsa-ai-dial', 'vsa-ai-session'}),
    'pjsip': config('/etc/asterisk/pjsip-android.conf', allowed={
        'type', 'bind', 'protocol', 'transport', 'context', 'aors', 'auth', 'identify_by',
        'media_encryption', 'trust_id_inbound', 'send_pai', 'disallow', 'allow',
        'rewrite_contact', 'rtp_symmetric', 'force_rport', 'direct_media', 'match'}),
}
print(json.dumps(data, indent=2))
