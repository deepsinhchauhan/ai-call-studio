"""Bounded regression checks for the six source-audit leads; dummy data only."""
import asyncio
import base64
import io
import json
import os
import socket
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from ai_engine.local.runtime import SpeechWorker
from ai_engine.local.llm import LocalLLM,MAX_SSE_LINE_BYTES,MAX_SSE_RESPONSE_BYTES


class SpeechProcess:
    def __init__(self):
        self.returncode=None;self.writes=[];self.killed=False
        self.stdin=SimpleNamespace(write=self.write,drain=AsyncMock())
        self.stdout=SimpleNamespace(readline=self.readline)
    def write(self,data):self.body=json.loads(data);self.writes.append(self.body)
    async def readline(self):
        await asyncio.sleep(0)
        return (json.dumps({'ready':True} if self.body['op']=='load' else {'text':'Hello'})+'\n').encode()
    def kill(self):self.killed=True;self.returncode=-1
    async def wait(self):return self.returncode


async def test_cancelled_queued_speech_is_never_sent_to_worker(monkeypatch):
    process=SpeechProcess();monkeypatch.setattr(asyncio,'create_subprocess_exec',AsyncMock(return_value=process))
    runtime=SpeechWorker();await runtime.load()
    started,release=asyncio.Event(),asyncio.Event()
    original=process.stdout.readline
    first_pcm=b'\0'*320;discarded_pcm=b'\1'*320;next_pcm=b'\2'*320
    async def read():
        if process.body.get('audio')==base64.b64encode(first_pcm).decode():
            started.set();await release.wait()
        return await original()
    process.stdout.readline=read
    first=asyncio.create_task(runtime.transcribe(first_pcm));await started.wait()
    discarded=asyncio.create_task(runtime.transcribe(discarded_pcm))
    while len(runtime.pending)<2:await asyncio.sleep(0)
    discarded.cancel();await asyncio.gather(discarded,return_exceptions=True)
    following=asyncio.create_task(runtime.transcribe(next_pcm))
    release.set()
    assert await first=='Hello' and await following=='Hello'
    assert [r.get('audio') for r in process.writes[1:]]==[
        base64.b64encode(first_pcm).decode(),base64.b64encode(next_pcm).decode()]
    await runtime.close()


async def test_warm_boundary_clears_old_work_and_retains_only_idle_models(monkeypatch):
    first,second=SpeechProcess(),SpeechProcess()
    monkeypatch.setattr(asyncio,'create_subprocess_exec',AsyncMock(side_effect=[first,second]))
    runtime=SpeechWorker();await runtime.load()
    await runtime.cancel_pending()
    assert runtime.loaded and not first.killed
    started=asyncio.Event()
    async def blocked():started.set();await asyncio.Event().wait()
    first.stdout.readline=blocked
    consumer=asyncio.create_task(runtime.transcribe(b'\0'*320));await started.wait()
    consumer.cancel();await asyncio.gather(consumer,return_exceptions=True)
    await runtime.cancel_pending()
    assert first.killed and not runtime.pending and not runtime.loaded
    assert await runtime.load() and await runtime.transcribe(b'\0'*320)=='Hello'
    assert runtime.process is second
    await runtime.close()


async def test_speech_queue_wait_is_part_of_request_deadline(monkeypatch):
    process=SpeechProcess();monkeypatch.setattr(asyncio,'create_subprocess_exec',AsyncMock(return_value=process))
    runtime=SpeechWorker();await runtime.load();runtime.request_timeout=1
    started,release=asyncio.Event(),asyncio.Event()
    original=process.stdout.readline
    async def blocked():started.set();await release.wait();return await original()
    process.stdout.readline=blocked
    first=asyncio.create_task(runtime.transcribe(b'\0'*320));await started.wait()
    runtime.request_timeout=.02
    with pytest.raises(TimeoutError):await runtime.transcribe(b'\1'*320)
    assert not process.killed and len(process.writes)==2
    release.set();assert await first=='Hello'
    await runtime.close()


async def test_warm_call_teardown_invalidates_outstanding_speech():
    from test_hybrid_session import Studio,session
    from ai_engine.settings import EngineSettings
    studio=Studio(EngineSettings(warm_local=True),elapsed=301)
    call,_,writer=session(studio)
    await asyncio.wait_for(call.run(),1)
    call.speech.cancel_pending.assert_awaited_once()
    call.speech.close.assert_not_awaited()
    assert writer.closed


def http_response(body):
    from http.client import HTTPResponse
    class Socket:
        def makefile(self,*args):
            return io.BytesIO(b'HTTP/1.1 200 OK\r\nContent-Length: '+str(len(body)).encode()+b'\r\n\r\n'+body)
    response=HTTPResponse(Socket());response.begin()
    return response


@pytest.mark.parametrize('body',[b'data: '+b'x'*100000,b': keepalive\n'*7000])
async def test_sse_limits_all_wire_bytes_before_allocating_a_whole_line(monkeypatch,body):
    response=http_response(body);reads=[];original=response.readline
    def read(limit=-1):
        assert 0<limit<=MAX_SSE_LINE_BYTES+1
        data=original(limit);reads.append(len(data));return data
    response.readline=read
    model=LocalLLM();monkeypatch.setattr(model,'_request',lambda *a:response)
    with pytest.raises(ValueError,match='byte limit'):
        async for _ in model.stream([]):pass
    assert max(reads)<=MAX_SSE_LINE_BYTES+1
    assert sum(reads)<=MAX_SSE_RESPONSE_BYTES+1 and response.closed


async def test_cancelling_sse_unblocks_the_current_socket_read(monkeypatch):
    started,released,finished,closed=(threading.Event() for _ in range(4))
    lock=threading.Lock();shutdown=[]
    def stop_socket(how):shutdown.append(how);released.set()
    class Response:
        fp=SimpleNamespace(raw=SimpleNamespace(_sock=SimpleNamespace(shutdown=stop_socket)))
        def __enter__(self):return self
        def __exit__(self,*a):self.close()
        def readline(self,limit):
            with lock:
                started.set()
                assert released.wait(2),'Reader was not interrupted'
                finished.set();return b''
        def close(self):
            with lock:closed.set()
    model=LocalLLM();monkeypatch.setattr(model,'_request',lambda *a:Response())
    async def consume():return [part async for part in model.stream([])]
    consumer=asyncio.create_task(consume())
    assert await asyncio.wait_for(asyncio.to_thread(started.wait,1),1.5)
    consumer.cancel();await asyncio.wait_for(asyncio.gather(consumer,return_exceptions=True),1.5)
    assert shutdown==[socket.SHUT_RDWR] and finished.is_set() and closed.is_set()


def test_provisioned_credentials_are_private_from_initial_creation(tmp_path,monkeypatch):
    from test_deployment import provision
    real_open=os.open;created=[];ownership=[];grants=[]
    def create(name,flags,mode=0o777):
        descriptor=real_open(name,flags,mode)
        created.append((flags,mode))
        if os.name=='posix':assert os.fstat(descriptor).st_mode&0o077==0
        return descriptor
    def own(descriptor,uid,gid):
        assert os.fstat(descriptor).st_size==0
        ownership.append((uid,gid))
    def grant(descriptor,mode):
        assert os.fstat(descriptor).st_size==len('dummy-marker')
        grants.append(mode)
    monkeypatch.setattr(provision.os,'open',create)
    monkeypatch.setattr(provision.os,'fchown',own,raising=False)
    monkeypatch.setattr(provision.os,'fchmod',grant,raising=False)
    mask=os.umask(0o022)
    try:provision.write_credentials(tmp_path/'credential','dummy-marker',1234)
    finally:os.umask(mask)
    assert created[0][0]&os.O_EXCL and created[0][1]==0o600
    assert ownership==[(0,1234)] and grants==[0o640]
    assert (tmp_path/'credential').read_text()=='dummy-marker'
    with pytest.raises(FileExistsError):provision.write_credentials(tmp_path/'credential','overwrite',1234)
    assert (tmp_path/'credential').read_text()=='dummy-marker'


def test_migration_backup_is_private_before_the_first_write(tmp_path,monkeypatch):
    import migrate
    class Cursor:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def execute(self,sql):self.sql=sql
        def fetchone(self):
            if 'COUNT(*)' in self.sql:return {'n':0}
            if self.sql.startswith('SHOW TABLES'):return None
            return {'Create Table':'dummy schema'}
        def fetchall(self):
            if self.sql.startswith('SHOW INDEX'):return [{'Key_name':n} for n in ['idx_calls_started','idx_calls_phone','idx_calls_contact']]
            columns=migrate.TRANSCRIPT_COLUMNS if 'transcripts' in self.sql else migrate.COLUMNS
            return [{'Field':name} for name in columns]
        def fetchmany(self,size):return []
    connection=SimpleNamespace(cursor=lambda *a:Cursor(),commit=lambda:None)
    original=os.open;created=[]
    def create(name,flags,mode=0o777):
        descriptor=original(name,flags,mode);created.append((flags,mode))
        if os.name=='posix':assert os.fstat(descriptor).st_mode&0o077==0
        return descriptor
    monkeypatch.setattr(migrate.os,'open',create)
    mask=os.umask(0o022)
    try:path=migrate.migrate(connection,tmp_path/'backup')
    finally:os.umask(mask)
    assert created and created[0][0]&os.O_EXCL and created[0][1]==0o600
    assert 'dummy schema' in path.read_text()
