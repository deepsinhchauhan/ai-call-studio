import importlib.util
import json
from pathlib import Path
import zipfile
import pytest

def module(name):
    spec=importlib.util.spec_from_file_location(name,Path('scripts')/(name+'.py'))
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result

release=module('release');remote=module('deploy_remote');provision=module('provision_telephony')


def test_bundle_is_allowlisted_and_verified(tmp_path):
    folder=release.build(tmp_path)
    manifest,files=remote.read_bundle(folder/'release.zip')
    assert set(files)==remote.ALLOWED
    assert '.env' not in files
    assert not any('venv' in name or 'test' in name or '.git' in name for name in files)
    assert set(manifest['previous'])==set(files)


def test_bundle_rejects_extra_secret_file(tmp_path):
    folder=release.build(tmp_path)
    with zipfile.ZipFile(folder/'release.zip','a') as archive:archive.writestr('.env','must never upload')
    with pytest.raises(ValueError,match='Unexpected'):remote.read_bundle(folder/'release.zip')


def test_reviewed_bundle_can_be_verified_without_rebuilding(tmp_path):
    folder=release.build(tmp_path)
    before=(folder/'release.zip').read_bytes()
    assert release.verify(folder)==json.loads((folder/'manifest.json').read_text())['release_id']
    assert (folder/'release.zip').read_bytes()==before


def test_reviewed_bundle_rejects_mismatching_external_manifest(tmp_path):
    folder=release.build(tmp_path)
    manifest=json.loads((folder/'manifest.json').read_text())
    manifest['release_id']='20261202T000000Z-1234abcd'
    (folder/'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match='manifest does not match'):release.verify(folder)


def test_bundle_rejects_checksum_mismatch(tmp_path):
    folder=release.build(tmp_path)
    with zipfile.ZipFile(folder/'release.zip') as archive:
        entries={name:archive.read(name) for name in archive.namelist()}
    entries['backend/app.py']=b'corrupted'
    with zipfile.ZipFile(folder/'release.zip','w') as archive:
        for name,data in entries.items():archive.writestr(name,data)
    with pytest.raises(ValueError,match='checksum'):remote.read_bundle(folder/'release.zip')


def test_path_guards_and_restore(tmp_path,monkeypatch):
    monkeypatch.setattr(remote,'ROOT',tmp_path/'app');remote.ROOT.mkdir()
    monkeypatch.setattr(remote,'BACKUPS',tmp_path/'backups')
    remote.write_file(remote.ROOT,'backend/app.py',b'old code')
    backup=remote.backup({'release_id':'test-release'})
    remote.write_file(remote.ROOT,'backend/app.py',b'new code')
    remote.write_file(remote.ROOT,'backend/phone.py',b'new file')
    remote.restore(backup)
    assert (remote.ROOT/'backend/app.py').read_bytes()==b'old code'
    assert not (remote.ROOT/'backend/phone.py').exists()
    with pytest.raises(ValueError):remote.safe_path(remote.ROOT,'../.env')
    with pytest.raises(ValueError):remote.safe_path(remote.ROOT,'.env')


def test_rolled_back_release_reuses_only_verified_backup(tmp_path,monkeypatch):
    import hashlib
    monkeypatch.setattr(remote,'ROOT',tmp_path/'app');remote.ROOT.mkdir()
    monkeypatch.setattr(remote,'BACKUPS',tmp_path/'backups')
    remote.write_file(remote.ROOT,'backend/app.py',b'original')
    previous={name:None for name in remote.ALLOWED}
    previous['backend/app.py']=hashlib.sha256(b'original').hexdigest()
    manifest={'release_id':'retry-test','previous':previous}
    directory=remote.backup(manifest)
    assert remote.backup(manifest)==directory
    (directory/'backend/app.py').write_bytes(b'changed backup')
    with pytest.raises(ValueError,match='approved source baseline'):remote.backup(manifest)


def test_dialplan_change_preserves_unrelated_contexts():
    original='; top comment\n[unrelated]\nexten => s,1,NoOp()\n'
    original+=''.join('['+name+']\nexten => s,1,Hangup()\n' for name in sorted(provision.CONTEXTS))
    template=Path('asterisk/extensions-call-studio.conf.example').read_text()
    result=provision.replace_contexts(original,template)
    assert '[unrelated]\nexten => s,1,NoOp()' in result
    assert 'AudioSocket(${STUDIO_SESSION},127.0.0.1:9019)' in result
    assert 'TIMEOUT(absolute)=300' in result
    with pytest.raises(ValueError):provision.replace_contexts(original+'[android-inbound]\n',template)


def test_failed_remote_health_rolls_back_source(tmp_path,monkeypatch):
    folder=release.build(tmp_path/'release')
    monkeypatch.setattr(remote,'ROOT',tmp_path/'app');remote.ROOT.mkdir()
    monkeypatch.setattr(remote,'BACKUPS',tmp_path/'backups')
    baseline=json.loads((release.ROOT/'deploy/baseline.json').read_text())
    # Make a synthetic reviewed baseline, exercising the complete deploy transaction.
    with zipfile.ZipFile(folder/'release.zip') as archive:entries={n:archive.read(n) for n in archive.namelist()}
    manifest=json.loads(entries['manifest.json'])
    for name in remote.ALLOWED:
        data=entries[name] if name=='backend/requirements.txt' else b'old'
        remote.write_file(remote.ROOT,name,data)
        import hashlib
        manifest['previous'][name]=hashlib.sha256(data).hexdigest()
    entries['manifest.json']=json.dumps(manifest).encode()
    with zipfile.ZipFile(folder/'release.zip','w') as archive:
        for name,data in entries.items():archive.writestr(name,data)
    monkeypatch.setattr(remote,'idle',lambda:None)
    monkeypatch.setattr(remote,'preflight_models',lambda files:None)
    transitions=[]
    commands=[]
    monkeypatch.setattr(remote,'stop',lambda:transitions.append('stop'))
    monkeypatch.setattr(remote,'start',lambda:transitions.append('start'))
    def run(args):
        commands.append(args)
        if str(args[-1]).endswith('healthcheck.py'):raise RuntimeError('unhealthy')
    monkeypatch.setattr(remote,'run',run)
    with pytest.raises(RuntimeError,match='unhealthy'):remote.deploy(folder/'release.zip')
    assert (remote.ROOT/'backend/app.py').read_bytes()==b'old'
    assert transitions==['stop','start','start']
    migration=next(args for args in commands if '--apply' in args)
    assert migration[:2]==['sudo','-n']
    assert migration[migration.index('--admin-socket')+1]=='/var/run/mysqld/mysqld.sock'
