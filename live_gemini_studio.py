"""Single existing AudioSocket listener; native Gemini and configurable fallback."""
import asyncio
import os
from google import genai
from bridge_hooks import StudioCall
from ai_engine.call_session import CallSession
from ai_engine.health import HealthManager
from ai_engine.local.runtime import SpeechWorker
from ai_engine.secrets import read_key

HOST, PORT = '127.0.0.1', 9019
MODEL = 'gemini-3.8-live'
client = None
_client_key = None
active_call = False
health = HealthManager()
speech = None


def live_client():
    global client, _client_key
    key = read_key('gemini','https://generativelanguage.googleapis.com')
    if client is None or (_client_key is not None and _client_key != key):
        if client: client.close()
        client = genai.Client(api_key=key, http_options={'api_version':'v1beta'})
        _client_key = key
    return client


async def handle_call(reader, writer):
    global active_call, speech
    if active_call:
        writer.close()
        await writer.wait_closed()
        return
    active_call = True
    speech = speech or SpeechWorker()
    try:
        await CallSession(reader, writer, StudioCall, speech, health, live_client).run()
    finally:
        active_call = False


async def main():
    global speech
    speech = SpeechWorker()
    async def warm():
        import json,urllib.request
        def configuration():
            req=urllib.request.Request('http://127.0.0.1:8765/internal/engine/config',headers={'Authorization':'Bearer '+os.environ['ENGINE_TOKEN']})
            with urllib.request.urlopen(req,timeout=4) as response:return json.load(response)
        try:
            cfg=await asyncio.to_thread(configuration)
            if cfg.get('warm_local'):await speech.load()
        except Exception as exc:print('Local warm-up unavailable:',type(exc).__name__,flush=True)
    warm_task=asyncio.create_task(warm())
    server = await asyncio.start_server(handle_call, HOST, PORT)
    print(f'Call Studio hybrid bridge ready on {HOST}:{PORT}', flush=True)
    try:
        async with server:
            await server.serve_forever()
    finally:
        warm_task.cancel()
        await asyncio.gather(warm_task,return_exceptions=True)
        await speech.close()
        if client:
            client.close()


if __name__ == '__main__':
    asyncio.run(main())
