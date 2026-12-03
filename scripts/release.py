"""Build a source-only deployment ZIP from an explicit allowlist."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import uuid
import zipfile
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parent.parent
FILES=['backend/app.py','backend/phone.py','backend/telephony.py','backend/migrate.py',
       'backend/requirements.txt','web/out/index.html','web/out/app.js','web/out/call-state.js',
       'web/out/views.js','web/out/templates.js','backend/call_templates.py','web/out/styles.css',
       'web/out/demo.html','web/out/demo.js','web/out/demo.css','web/out/fonts/ibm-plex-sans-400.ttf',
       'web/out/fonts/ibm-plex-sans-500.ttf','web/out/fonts/ibm-plex-sans-600.ttf','web/out/fonts/OFL.txt',
       'bridge_hooks.py','bridge_control.py','live_gemini_studio.py','start_api.sh','start_bridge.sh',
       'asterisk/metadata_agi.py','asterisk/extensions-call-studio.conf.example',
       'asterisk/manager-call-studio.conf.example','scripts/healthcheck.py','scripts/inject_engine_fault.py']
FILES += ['ai_engine/__init__.py', 'ai_engine/base.py', 'ai_engine/call_session.py', 'ai_engine/conversation.py', 'ai_engine/gemini_live.py', 'ai_engine/health.py', 'ai_engine/http_client.py', 'ai_engine/local/__init__.py', 'ai_engine/local/llm.py', 'ai_engine/local/runtime.py', 'ai_engine/local/stt.py', 'ai_engine/local/tts.py', 'ai_engine/local/vad.py', 'ai_engine/local/worker.py', 'ai_engine/local_pipeline.py', 'ai_engine/metrics.py', 'ai_engine/model_config.py', 'ai_engine/router.py', 'ai_engine/secrets.py', 'ai_engine/settings.py', 'ai_engine/summary.py', 'ai_engine/text_provider.py', 'web/out/engine-settings.js', 'assets/announcements/unavailable.wav', 'assets/announcements/transition.wav', 'assets/announcements/consent.wav']


def build(destination=None):
    release_id=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
    dest=Path(destination) if destination else ROOT/'.artifacts/releases'/release_id
    dest.mkdir(parents=True,exist_ok=True)
    baseline=ROOT/'.artifacts/deployed-baseline.json'
    if not baseline.exists():baseline=ROOT/'deploy/baseline.json'
    previous=json.loads(baseline.read_text(encoding='utf-8-sig'))
    manifest={'release_id':release_id,'files':{},'previous':{}}
    with zipfile.ZipFile(dest/'release.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            data=(ROOT/name).read_bytes()
            manifest['files'][name]=hashlib.sha256(data).hexdigest()
            manifest['previous'][name]=previous.get(name)
            archive.writestr(name,data)
        archive.writestr('manifest.json',json.dumps(manifest,indent=2))
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    return dest


def verify(destination):
    """Validate a previously reviewed bundle without rebuilding or connecting remotely."""
    directory=Path(destination)
    spec=importlib.util.spec_from_file_location('call_studio_deploy_remote',ROOT/'scripts/deploy_remote.py')
    remote=importlib.util.module_from_spec(spec);spec.loader.exec_module(remote)
    manifest,_=remote.read_bundle(directory/'release.zip')
    if json.loads((directory/'manifest.json').read_text(encoding='utf-8-sig'))!=manifest:
        raise ValueError('Local manifest does not match the reviewed ZIP')
    return manifest['release_id']


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    action=parser.add_mutually_exclusive_group()
    action.add_argument('--destination');action.add_argument('--verify')
    args=parser.parse_args()
    print(verify(args.verify) if args.verify else build(args.destination))
