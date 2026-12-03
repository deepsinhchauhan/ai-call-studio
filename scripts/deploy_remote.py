"""Run over SSH only after deployment approval. Only Call Studio paths/services.

No dependency upgrades, environment overwrite, Caddy edits, or Asterisk edits.
An additive DB migration precedes startup; source rollback preserves new columns/data.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

ROOT=Path(os.environ.get('CALL_STUDIO_ROOT','/srv/call-studio'))
BACKUPS=ROOT.parent/'call-studio-backups'
ALLOWED={'backend/app.py','backend/phone.py','backend/telephony.py','backend/migrate.py',
    'backend/requirements.txt','web/out/index.html','web/out/app.js','web/out/call-state.js',
    'web/out/views.js','web/out/templates.js','backend/call_templates.py','web/out/styles.css',
    'web/out/demo.html','web/out/demo.js','web/out/demo.css','web/out/fonts/ibm-plex-sans-400.ttf',
    'web/out/fonts/ibm-plex-sans-500.ttf','web/out/fonts/ibm-plex-sans-600.ttf','web/out/fonts/OFL.txt',
    'bridge_hooks.py','bridge_control.py','live_gemini_studio.py','start_api.sh','start_bridge.sh',
    'asterisk/metadata_agi.py','asterisk/extensions-call-studio.conf.example',
    'asterisk/manager-call-studio.conf.example','scripts/healthcheck.py','scripts/inject_engine_fault.py'}
ALLOWED.update(['ai_engine/__init__.py', 'ai_engine/base.py', 'ai_engine/call_session.py', 'ai_engine/conversation.py', 'ai_engine/gemini_live.py', 'ai_engine/health.py', 'ai_engine/http_client.py', 'ai_engine/local/__init__.py', 'ai_engine/local/llm.py', 'ai_engine/local/runtime.py', 'ai_engine/local/stt.py', 'ai_engine/local/tts.py', 'ai_engine/local/vad.py', 'ai_engine/local/worker.py', 'ai_engine/local_pipeline.py', 'ai_engine/metrics.py', 'ai_engine/model_config.py', 'ai_engine/router.py', 'ai_engine/secrets.py', 'ai_engine/settings.py', 'ai_engine/summary.py', 'ai_engine/text_provider.py', 'web/out/engine-settings.js', 'assets/announcements/unavailable.wav', 'assets/announcements/transition.wav', 'assets/announcements/consent.wav'])


def safe_path(root,name):
    if name not in ALLOWED:raise ValueError('File is not in the deployment allowlist')
    candidate=root/name
    if not candidate.resolve().is_relative_to(root.resolve()):raise ValueError('Unsafe deployment path')
    if candidate.is_symlink():raise ValueError('Symlink targets are not supported')
    return candidate


def read_bundle(path):
    with zipfile.ZipFile(path) as archive:
        if len(archive.namelist())!=len(set(archive.namelist())):raise ValueError('Duplicate ZIP entry')
        if sum(info.file_size for info in archive.infolist())>5_000_000:raise ValueError('Release is too large')
        manifest=json.loads(archive.read('manifest.json'))
        if set(manifest['files'])!=ALLOWED or set(archive.namelist())!=ALLOWED|{'manifest.json'}:
            raise ValueError('Unexpected release file')
        if not re.fullmatch(r'\d{8}T\d{6}Z-[0-9a-f]{8}',manifest['release_id']):raise ValueError('Invalid release ID')
        files={name:archive.read(name) for name in ALLOWED}
        for name,data in files.items():
            if hashlib.sha256(data).hexdigest()!=manifest['files'][name]:raise ValueError('Release checksum failed')
        return manifest,files


def write_file(root,name,data):
    target=safe_path(root,name);target.parent.mkdir(parents=True,exist_ok=True)
    mode=(target.stat().st_mode & 0o777) if target.exists() else 0o644
    fd,temp=tempfile.mkstemp(prefix='.callstudio-',dir=target.parent)
    try:
        with os.fdopen(fd,'wb') as output:output.write(data)
        os.chmod(temp,mode);os.replace(temp,target)
    finally:
        if os.path.exists(temp):os.unlink(temp)


def run(args):
    subprocess.run(args,check=True,timeout=90,stdout=subprocess.DEVNULL)


def idle():
    python=ROOT/'backend/.venv/bin/python'
    code="import sys;sys.path.insert(0,'backend');from migrate import connect;c=connect();x=c.cursor();x.execute(\"SELECT COUNT(*) AS n FROM calls WHERE status IN ('active','dialing','connecting')\");print(x.fetchone()['n']);c.close()"
    # Old releases do not have migrate.py yet; use the existing backend's db instead.
    if not (ROOT/'backend/migrate.py').exists():
        code="import sys;sys.path.insert(0,'backend');from app import db\nwith db() as x:\n x.execute(\"SELECT COUNT(*) AS n FROM calls WHERE status='active'\");print(x.fetchone()['n'])"
    count=subprocess.check_output([str(python),'-B','-c',code],cwd=ROOT,text=True,timeout=10).strip()
    if count!='0':raise RuntimeError('A call is active; no deployment changes made')
    channels=subprocess.check_output(['sudo','-n','asterisk','-rx','core show channels count'],text=True,timeout=10)
    if not re.search(r'^0 active channels\s*$',channels,re.M):raise RuntimeError('Asterisk has active channels; deployment refused')


def stop():
    idle()
    try:
        run(['sudo','-n','systemctl','stop','call-studio-bridge.service'])
        run(['sudo','-n','systemctl','stop','call-studio-api.service'])
    except BaseException:
        start()
        raise


def start():
    run(['sudo','-n','systemctl','start','call-studio-api.service'])
    for attempt in range(20):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8765/',timeout=2):break
        except Exception:
            if attempt==19:raise RuntimeError('API did not start') from None
            time.sleep(.5)
    run(['sudo','-n','systemctl','start','call-studio-bridge.service'])
    time.sleep(1)
    for service in ('call-studio-api.service','call-studio-bridge.service'):
        run(['systemctl','is-active','--quiet',service])
    listener=subprocess.check_output(['ss','-lntH','sport = :9019'],text=True,timeout=10)
    if '127.0.0.1:9019' not in listener:raise RuntimeError('Studio AudioSocket listener is missing')


def backup(manifest):
    directory=BACKUPS/manifest['release_id']
    if directory.exists():
        # Retry the identical release after a verified source rollback. Never
        # overwrite its rollback checkpoint or accept an unrelated backup.
        existing=json.loads((directory/'backup.json').read_text())
        if set(existing)!=ALLOWED:raise ValueError('Existing backup manifest is invalid')
        for name,present in existing.items():
            saved=safe_path(directory,name)
            actual=hashlib.sha256(saved.read_bytes()).hexdigest() if present else None
            if actual!=manifest.get('previous',{}).get(name):
                raise ValueError('Existing backup does not match the approved source baseline')
        return directory
    directory.mkdir(parents=True,mode=0o700,exist_ok=False)
    existing={}
    for name in ALLOWED:
        source=safe_path(ROOT,name);existing[name]=source.exists()
        if source.exists():
            dest=directory/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
    (directory/'backup.json').write_text(json.dumps(existing))
    return directory


def restore(directory):
    existing=json.loads((directory/'backup.json').read_text())
    if set(existing)!=ALLOWED:raise ValueError('Invalid source backup manifest')
    for name,present in existing.items():
        target=safe_path(ROOT,name)
        if present:write_file(ROOT,name,(directory/name).read_bytes())
        elif target.exists():target.unlink()


def deploy(bundle):
    manifest,files=read_bundle(bundle)
    for name in ALLOWED:
        current=safe_path(ROOT,name)
        actual=hashlib.sha256(current.read_bytes()).hexdigest() if current.exists() else None
        if actual!=manifest['previous'].get(name):raise RuntimeError('Production source changed; compare before deploying: '+name)
    if (ROOT/'backend/requirements.txt').read_bytes()!=files['backend/requirements.txt']:
        raise RuntimeError('Dependency changes require a separately reviewed environment update')
    idle()
    preflight_models(files)
    if shutil.disk_usage(ROOT).free < 1_000_000_000:
        raise RuntimeError('At least 1 GB free space is required for source/database backups')
    directory=backup(manifest)
    stopped=False
    try:
        stop();stopped=True
        for name,data in files.items():write_file(ROOT,name,data)
        # DDL uses the existing OS-root socket authentication, never expanded app grants.
        run(['sudo','-n',str(ROOT/'backend/.venv/bin/python'),'-B',str(ROOT/'backend/migrate.py'),
             '--apply','--admin-socket','/var/run/mysqld/mysqld.sock',
             '--backup-dir',str(directory/'database')])
        start()
        run([str(ROOT/'backend/.venv/bin/python'),'-B',str(ROOT/'scripts/healthcheck.py')])
    except BaseException:
        if stopped:
            run(['sudo','-n','systemctl','stop','call-studio-bridge.service','call-studio-api.service'])
            restore(directory);start()
        raise
    print(json.dumps({'release_id':manifest['release_id'],'verified':True}))


def preflight_models(files):
    """Read-only verification of existing speech assets; never syncs model weights."""
    manifest_path=ROOT/'models/manifest.json'
    if not manifest_path.exists():
        return  # Optional local speech configuration is private to the installation.
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    roots=[ROOT.parent,Path.home()/'.cache/huggingface/hub']
    for row in manifest['files']:
        path=Path(row['path'])
        if not any(path.resolve().is_relative_to(root) for root in roots):
            raise ValueError('Model manifest references an unexpected location')
        if not path.is_file() or path.stat().st_size!=row['bytes']:
            raise RuntimeError('Existing speech model asset is missing or changed')
        if hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:
            raise RuntimeError('Existing speech model hash does not match the reviewed manifest')
    python=Path(manifest['speech_python'])
    if not python.is_file():raise RuntimeError('Existing speech virtualenv is missing')
    run([str(python),'-B','-c','import numpy,sherpa_onnx,onnxruntime'])


if __name__=='__main__':
    import fcntl
    if Path.cwd().resolve()!=ROOT.resolve():raise SystemExit('Refusing unexpected working directory')
    BACKUPS.mkdir(mode=0o700,exist_ok=True)
    os.umask(0o077)
    with (BACKUPS/'deployment.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if sys.argv[1]=='deploy':deploy(Path(sys.argv[2]))
        elif sys.argv[1]=='rollback':
            release=sys.argv[2]
            if not re.fullmatch(r'\d{8}T\d{6}Z-[0-9a-f]{8}',release):raise ValueError('Invalid release ID')
            directory=BACKUPS/release
            # Validate backup before stopping services.
            json.loads((directory/'backup.json').read_text())
            stop();restore(directory);start();print('Source rollback complete; database history preserved.')
        else:raise ValueError('Unknown deployment action')
