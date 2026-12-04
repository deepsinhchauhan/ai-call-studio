"""One-time Call Studio Asterisk setup. Review/default plan; --apply is explicit.

Run through the backend venv as root only AFTER approving the source deployment
and these exact templates. Never invoked by ordinary source deployments.
"""
import argparse
from datetime import datetime,timezone
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import time
from dotenv import dotenv_values

ROOT=Path(os.environ.get('CALL_STUDIO_ROOT','/srv/call-studio'))
CONTEXTS={'vsa-header','android-inbound','vsa-ai-dial','vsa-ai-session'}


def replace_contexts(original,template):
    def sections(text):
        matches=list(re.finditer(r'^\[([^]\r\n]+)\][^\r\n]*',text,re.M))
        return [(match.group(1),match.start(),matches[index+1].start() if index+1<len(matches) else len(text))
                for index,match in enumerate(matches)]
    replacement={name:template[start:end] for name,start,end in sections(template)}
    found=[name for name,_,_ in sections(original) if name in CONTEXTS]
    if set(found)!=CONTEXTS or len(found)!=len(CONTEXTS):
        raise ValueError('Expected exactly one existing copy of each Call Studio context')
    result=original
    for name,start,end in reversed(sections(original)):
        if name in CONTEXTS:result=result[:start]+replacement[name].rstrip()+'\n\n'+result[end:]
    return result


def command(args):
    return subprocess.check_output(args,text=True,timeout=20)


def write_credentials(path, contents, group_id):
    # Private from the first open, including when the caller's umask is 022.
    # Exclusive creation also refuses an existing file or symlink.
    with open(path, 'x', encoding='utf-8',
              opener=lambda name, flags: os.open(name, flags, 0o600)) as output:
        os.fchown(output.fileno(), 0, group_id)
        output.write(contents)
        output.flush()
        os.fchmod(output.fileno(), 0o640)


def apply():
    import grp
    import pwd
    if os.geteuid()!=0:raise RuntimeError('Administrator access is required for this explicit one-time setup')
    existing=Path('/etc/call-studio')
    manager_include=Path('/etc/asterisk/manager-call-studio.conf')
    if any(path.exists() for path in [existing/'ami.env',existing/'agi.env',manager_include,Path('/usr/local/lib/call-studio/metadata_agi.py')]):
        raise RuntimeError('Call Studio AMI configuration already exists; refusing credential replacement')
    for source in Path('/etc/asterisk').glob('manager*.conf'):
        if re.search(r'^\[callstudio\]\s*$',source.read_text(),re.M):
            raise RuntimeError('An AMI account named callstudio already exists; no changes made')
    channels=command(['asterisk','-rx','core show channels count'])
    if not re.search(r'^0 active channels\s*$',channels,re.M):raise RuntimeError('A call is active')
    from migrate import connect
    connection=connect()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS n FROM calls WHERE status IN ('active','dialing','connecting')")
            if cursor.fetchone()['n']:raise RuntimeError('A Call Studio call is active')
    finally:connection.close()
    extensions=Path('/etc/asterisk/extensions.conf');manager=Path('/etc/asterisk/manager.conf')
    changed=replace_contexts(extensions.read_text(),(ROOT/'asterisk/extensions-call-studio.conf.example').read_text())
    # Reuse the current loopback AMI listener. Never broaden or change global binding.
    listener=command(['ss','-lntH','sport = :5038'])
    if '127.0.0.1:5038' not in listener or re.search(r'(0\.0\.0\.0|\[::\]|\*):5038',listener):
        raise RuntimeError('The existing AMI listener must be loopback-only on port 5038')
    backup=ROOT.parent/'call-studio-backups'/('telephony-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    backup.mkdir(parents=True,mode=0o700,exist_ok=False)
    shutil.copy2(extensions,backup/'extensions.conf');shutil.copy2(manager,backup/'manager.conf')
    token=dotenv_values(ROOT/'.env')['ENGINE_TOKEN'];password=secrets.token_hex(32)
    asterisk_gid=grp.getgrnam('asterisk').gr_gid;ubuntu_gid=grp.getgrnam('ubuntu').gr_gid
    paths=[existing/'ami.env',existing/'agi.env',manager_include,Path('/usr/local/lib/call-studio/metadata_agi.py')]
    try:
        existing.mkdir(mode=0o755,exist_ok=True)
        write_credentials(existing/'ami.env','AMI_USERNAME=callstudio\nAMI_PASSWORD='+password+'\nAMI_PORT=5038\n',ubuntu_gid)
        write_credentials(existing/'agi.env','ENGINE_TOKEN='+token+'\n',asterisk_gid)
        installed=paths[-1];installed.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
        shutil.copyfile(ROOT/'asterisk/metadata_agi.py',installed);os.chmod(installed,0o755)
        write_credentials(manager_include,(ROOT/'asterisk/manager-call-studio.conf.example').read_text().replace('REPLACE_WITH_SEPARATE_RANDOM_AMI_PASSWORD',password),asterisk_gid)
        text=manager.read_text();line='#include "manager-call-studio.conf"'
        if line not in text:manager.write_text(text.rstrip()+'\n'+line+'\n')
        extensions.write_text(changed)
        command(['asterisk','-rx','dialplan reload']);command(['asterisk','-rx','manager reload'])
        loaded=command(['asterisk','-rx','dialplan show android-inbound'])
        if 'STUDIO_SESSION' not in loaded or 'metadata_agi.py' not in loaded:
            raise RuntimeError('The correlated inbound dialplan did not load')
        os.environ.update(AMI_USERNAME='callstudio',AMI_PASSWORD=password,AMI_PORT='5038')
        from telephony import AMI
        AMI()._exchange([('Action','Ping')])  # Authenticate without placing a call.
        command(['systemctl','stop','call-studio-bridge.service'])
        command(['systemctl','restart','call-studio-api.service'])
        command(['systemctl','start','call-studio-bridge.service'])
        for service in ('call-studio-api.service','call-studio-bridge.service'):
            command(['systemctl','is-active','--quiet',service])
        for attempt in range(20):
            try:
                command([str(ROOT/'backend/.venv/bin/python'),'-B',str(ROOT/'scripts/healthcheck.py')])
                break
            except subprocess.CalledProcessError:
                if attempt==19:raise
                time.sleep(.5)
    except BaseException:
        shutil.copy2(backup/'extensions.conf',extensions);shutil.copy2(backup/'manager.conf',manager)
        for path in paths:
            if path.exists():path.unlink()
        command(['asterisk','-rx','dialplan reload']);command(['asterisk','-rx','manager reload'])
        command(['systemctl','restart','call-studio-api.service','call-studio-bridge.service'])
        raise
    print('Call Studio telephony configured. Credentials were not printed. Backup: '+str(backup))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    if not args.apply:
        print('Plan only: replace four Call Studio dialplan contexts; install one AGI script; create a loopback-only AMI account and two restricted credential files. Existing .env, SIP TLS/SRTP, Caddy and unrelated contexts remain untouched.')
    else:
        import sys
        sys.path.insert(0,str(ROOT/'backend'))
        apply()
