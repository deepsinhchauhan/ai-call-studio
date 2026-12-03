"""Operator-only controlled test against one consenting active call.

Server must have ENABLE_ENGINE_FAULT_INJECTION=1 for the acceptance window.
Never changes provider credentials, network, Asterisk, or unrelated calls.
"""
import argparse
import json
import os
from pathlib import Path
import urllib.request
import uuid
from dotenv import load_dotenv


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--call-id',required=True,type=uuid.UUID)
    parser.add_argument('--category',default='quota_exhausted',choices=['connection_failed','quota_exhausted','rate_limited','service_unavailable','session_terminated','timeout'])
    args=parser.parse_args()
    root=Path(__file__).resolve().parent.parent
    load_dotenv(root/os.getenv('CALL_STUDIO_ENV_FILE','.env'))
    request=urllib.request.Request(f'http://127.0.0.1:8765/api/calls/{args.call_id}/engine-fault',
        data=json.dumps({'category':args.category}).encode(),
        headers={'Authorization':'Bearer '+os.environ['ADMIN_PASSWORD'],'Content-Type':'application/json'})
    with urllib.request.urlopen(request,timeout=5) as response: result=json.load(response)
    print(json.dumps(result))


if __name__=='__main__':main()
