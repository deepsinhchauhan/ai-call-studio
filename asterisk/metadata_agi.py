#!/usr/bin/env python3
"""Send one call's metadata to Call Studio. No audio, contacts sync or shell.

Install as /usr/local/lib/call-studio/metadata_agi.py after approval.
The separate /etc/call-studio/agi.env must be readable only by root/asterisk.
"""
import json
import re
import sys
import time
import uuid
import urllib.request
from pathlib import Path


class AGI:
    def __init__(self, source=sys.stdin, destination=sys.stdout):
        self.source, self.destination = source, destination
        self.env = {}
        for line in source:
            if not line.strip():
                break
            key, _, value = line.rstrip('\n').partition(': ')
            self.env[key] = value

    def command(self, value):
        self.destination.write(value + '\n')
        self.destination.flush()
        reply = self.source.readline().strip()
        match = re.fullmatch(r'200 result=1 \((.*)\)', reply)
        return match.group(1) if match else None

    def get(self, expression):
        return self.command('GET FULL VARIABLE ${' + expression + '}')

    def set(self, name, value):
        if not re.fullmatch(r'[A-Z_]+', name) or not re.fullmatch(r'[a-zA-Z0-9_-]+', value):
            raise ValueError('Invalid AGI value')
        self.command(f'SET VARIABLE {name} "{value}"')


def config(path=Path('/etc/call-studio/agi.env')):
    values = {}
    for line in path.read_text().splitlines():
        if line and not line.lstrip().startswith('#'):
            name, _, value = line.partition('=')
            values[name.strip()] = value.strip()
    return values


def post(path, body, token):
    for attempt in range(2):
        try:
            request = urllib.request.Request('http://127.0.0.1:8765/internal/' + path,
                data=json.dumps(body).encode(), method='POST', headers={
                    'Content-Type':'application/json', 'Authorization':'Bearer ' + token})
            with urllib.request.urlopen(request, timeout=3) as response:
                return json.load(response)
        except Exception:
            if attempt:
                raise
            time.sleep(.15)


def run(agi, direction, action, token):
    if direction not in {'incoming', 'outgoing'} or action not in {'start', 'ended'}:
        raise ValueError('Invalid mode')
    existing = agi.get('STUDIO_SESSION')
    session = str(uuid.UUID(existing)) if existing else str(uuid.uuid4())
    agi.set('STUDIO_SESSION', session)
    if action == 'ended':
        dialstatus = (agi.get('DIALSTATUS') or '').lower()
        reason = {'busy':'busy', 'noanswer':'no_answer', 'cancel':'cancelled',
                  'congestion':'gateway_unavailable', 'chanunavail':'gateway_unavailable'}.get(dialstatus,'remote_hangup')
        post('telephony/' + session + '/ended', {'status':'ended', 'hangup_reason':reason}, token)
        return
    presentation = agi.get('CALLERID(num-pres)') or ''
    pai = agi.get('PJSIP_HEADER(read,P-Asserted-Identity)') or '' if direction == 'incoming' else ''
    match = re.search(r'(?:sip:|tel:)([^@;>\s]+)', pai, re.I)
    number = match.group(1) if match else agi.env.get('agi_callerid')
    if direction == 'outgoing':
        # The backend already owns the recipient number and per-call instructions.
        number = None
    name = agi.env.get('agi_calleridname')
    if name in {number, 'unknown', 'Unknown', 'android-gw', ''}:
        name = None
    post('telephony', {'id':session, 'direction':direction, 'phone_raw':number,
         'contact_name':name, 'asterisk_channel':agi.env['agi_channel'],
         'telephony_uniqueid':agi.env['agi_uniqueid'],
         'withheld':direction == 'incoming' and any(x in presentation.lower() for x in ('prohib','restrict'))}, token)
    agi.set('STUDIO_METADATA_OK', '1')


if __name__ == '__main__':
    agi = AGI()
    try:
        run(agi, sys.argv[1], sys.argv[2], config()['ENGINE_TOKEN'])
    except Exception as exc:
        agi.set('STUDIO_METADATA_OK', '0')
        print('Call Studio metadata failed: ' + type(exc).__name__, file=sys.stderr)
