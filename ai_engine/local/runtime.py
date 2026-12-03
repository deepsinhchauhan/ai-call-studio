import asyncio
import base64
import json
import os
from pathlib import Path
import sys
from contextlib import suppress
from ..health import Category, ProviderFailure


class SpeechWorker:
    def __init__(self):
        self.process = None
        self.lock = asyncio.Lock()
        self.loaded = False
        self.pending = set()

    async def _request(self, body):
        async with self.lock:
            if self.process is None or self.process.returncode is not None:
                if body['op'] != 'load':
                    raise ProviderFailure(Category.LOCAL)
                from ..model_config import model_environment
                environment=model_environment()
                python = environment.get('LOCAL_PYTHON', sys.executable)
                self.process = await asyncio.create_subprocess_exec(
                    python, '-B', '-u', '-m', 'ai_engine.local.worker',
                    cwd=str(Path(__file__).resolve().parents[2]),
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL, limit=4*1024*1024,
                    env={**environment, 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1','PYTHONIOENCODING':'utf-8'})
            try:
                self.process.stdin.write((json.dumps(body, ensure_ascii=False)+'\n').encode())
                await self.process.stdin.drain()
                line = await asyncio.wait_for(self.process.stdout.readline(), 40 if body['op']=='load' else 25)
                result = json.loads(line)
                if 'error' in result:
                    raise ProviderFailure(Category.LOCAL)
                return result
            except BaseException:
                await self.close()
                raise

    async def request(self, body):
        # Cancellation discards the result, but does not overlap non-cancellable CPU inference.
        task = asyncio.create_task(self._request(body))
        self.pending.add(task)
        def done(t):
            self.pending.discard(t)
            if not t.cancelled():
                t.exception()
        task.add_done_callback(done)
        return await asyncio.shield(task)

    async def load(self):
        if not self.loaded:
            result = await self.request({'op': 'load'})
            self.loaded = bool(result.get('ready'))
        return self.loaded

    async def transcribe(self, pcm):
        result = await self.request({'op': 'stt', 'audio': base64.b64encode(pcm).decode()})
        return result['text']

    async def synthesize(self, text, voice):
        result = await self.request({'op': 'tts', 'text': text, 'voice': voice})
        return base64.b64decode(result['audio'], validate=True), int(result['rate'])

    async def close(self):
        self.loaded = False
        process, self.process = self.process, None
        if process and process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
        if asyncio.current_task() not in self.pending:
            pending=tuple(self.pending)
            for task in pending: task.cancel()
            await asyncio.gather(*pending,return_exceptions=True)
