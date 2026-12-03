import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import pytest
from ai_engine.base import Event
from ai_engine.conversation import Conversation, RecentAudio
from ai_engine.health import Category, HealthManager, ProviderFailure, normalize
from ai_engine.settings import EngineSettings
from ai_engine.router import EngineRouter
from ai_engine.local.vad import VAD
from ai_engine.local_pipeline import LocalPipeline, validate_action


class Error(Exception):
    def __init__(self, code, message='redacted', headers=None):
        super().__init__(message); self.code=code; self.headers=headers or {}


@pytest.mark.parametrize('error,category',[
    (Error(401),Category.AUTH),(Error(403),Category.AUTH),(Error(429),Category.RATE),
    (Error(429,'quota exhausted'),Category.QUOTA),(Error(503),Category.SERVER),
    (TimeoutError(),Category.TIMEOUT),(ConnectionError(),Category.NETWORK),
    (RuntimeError('websocket closed'),Category.CLOSED),(ValueError('bad config'),Category.CONFIG)])
def test_failure_normalization(error,category):
    result=normalize(error)
    assert result.category==category and str(result)==category.value


def test_health_cooldown_auth_and_configuration_recovery():
    now=[0]; health=HealthManager(lambda:now[0])
    health.failure('gemini',ProviderFailure(Category.RATE,100),60)
    assert not health.eligible('gemini')
    now[0]=101
    assert health.eligible('gemini') and not health.eligible('gemini')
    health.success('gemini',123)
    assert health.snapshot()['gemini']['average_response_ms']==123
    health.failure('gemini',ProviderFailure(Category.AUTH),10)
    now[0]=10000; assert not health.eligible('gemini')
    health.configure('gemini','new-key-fingerprint'); assert health.eligible('gemini')


def state():
    return Conversation('one-call','Collect a delivery window','Ask consent','Hindi',objective='Arrange delivery')


def test_bounded_context_audio_and_unique_turns():
    conversation=state(); start=conversation.started
    conversation.consent='granted'; conversation.collected={'name':'Asha'}
    event=Event('transcript',text='My name is Asha',speaker='caller',turn='input1')
    assert conversation.add(event,'gemini')
    assert conversation.add(event,'gemini') is None
    assert conversation.context()['collected']=={'name':'Asha'}
    assert conversation.context()['consent']=='granted' and conversation.started==start
    recent=RecentAudio(2)
    for _ in range(200):recent.add(b'x'*320)
    assert len(recent.snapshot())==32000
    recent.acknowledge(recent.sequence); assert recent.size==0


def test_vad_silence_short_ack_pause_and_endpoint():
    vad=VAD()
    for _ in range(100): assert vad.feed(b'\0'*320)==(False,None)
    assert not vad.active
    frames=[vad.feed(b'\xff\x07'*160) for _ in range(5)]
    assert any(start for start,_ in frames)
    for _ in range(20):assert vad.feed(b'\0'*320)[1] is None
    # A short pause is retained within the same utterance.
    for _ in range(5):vad.feed(b'\xff\x07'*160)
    result=None
    for _ in range(30):_,result=vad.feed(b'\0'*320)
    assert result and len(result)<15*16000 and not vad.active


class FakeProvider:
    def __init__(self,name,events=(),failure=None):
        self.name=name;self.initial=list(events);self.failure=failure
        self.audio=[];self.opened=0;self.closed=0;self.context=None
        self.ready=asyncio.Event()
    async def open(self,conversation):
        self.opened+=1;self.context=conversation.context();self.ready.set()
        if self.failure:raise self.failure
    async def send_audio(self,pcm):self.audio.append(pcm)
    async def instruct(self,text):pass
    async def events(self):
        for event in self.initial:
            if isinstance(event,Exception):raise event
            yield event
        await asyncio.Event().wait()
    async def close(self):self.closed+=1


async def cancel(task):
    task.cancel();await asyncio.gather(task,return_exceptions=True)


@pytest.mark.parametrize('failure',[
    Error(401),Error(403),Error(429),Error(429,'quota exhausted'),Error(503),
    TimeoutError(),ConnectionError(),RuntimeError('websocket disconnected')])
async def test_mid_call_failure_keeps_context_call_clock_and_audio(failure):
    conversation=state();conversation.greeting_started=True;conversation.consent='granted'
    conversation.collected={'name':'Asha'};conversation.pending_questions=['Preferred time?']
    start=conversation.started
    primary=FakeProvider('gemini',[Event('transcript',text='Tomorrow morning',speaker='caller',turn='g0'),failure])
    local=FakeProvider('local');events=[];ready=asyncio.Event()
    async def sink(event):
        events.append(event)
        if event.kind=='engine' and event.data['final_provider']=='local' and event.data['engine_status']=='active':ready.set()
    router=EngineRouter(EngineSettings(fallback_provider='local'),conversation,[('gemini',lambda:primary),('local',lambda:local)],HealthManager(),sink)
    router.receive_audio(b'\xff\x07'*160)
    task=asyncio.create_task(router.run());await asyncio.wait_for(ready.wait(),1)
    assert local.context['history'][0]['text']=='Tomorrow morning'
    assert local.context['consent']=='granted' and local.context['greeting_already_started']
    assert local.context['collected']=={'name':'Asha'}
    assert conversation.call_id=='one-call' and conversation.started==start
    assert len(conversation.switches)==1 and primary.closed==1
    await asyncio.sleep(0);assert local.audio
    assert any(e.kind=='interrupted' for e in events)
    await cancel(task);assert local.closed==1


@pytest.mark.parametrize('mode,expected',[('gemini_only','gemini'),('local_only','local'),('pipeline_only','local')])
async def test_explicit_mode_never_uses_other_provider(mode,expected):
    primary=FakeProvider('gemini',failure=Error(401));local=FakeProvider('local')
    router=EngineRouter(EngineSettings(mode=mode,fallback_provider='local'),state(),[('gemini',lambda:primary),('local',lambda:local)],HealthManager(),AsyncMock())
    task=asyncio.create_task(router.run())
    await asyncio.sleep(.02)
    if expected=='local':assert local.opened==1 and primary.opened==0
    else:assert primary.opened==1 and local.opened==0
    await cancel(task)


@pytest.mark.parametrize('error,attempts',[(Error(503),3),(Error(429),1),(Error(401),1)])
async def test_retries_are_bounded(error,attempts):
    primary=FakeProvider('gemini',failure=error)
    router=EngineRouter(EngineSettings(mode='gemini_only',retries=2,retry_delay=0),state(),[('gemini',lambda:primary)],HealthManager(),AsyncMock())
    await router.run(); assert primary.opened==attempts


async def test_caller_silence_and_normal_turn_do_not_fail_over():
    primary=FakeProvider('gemini',[Event('turn_complete',turn='g0')]);local=FakeProvider('local')
    router=EngineRouter(EngineSettings(),state(),[('gemini',lambda:primary),('local',lambda:local)],HealthManager(),AsyncMock())
    task=asyncio.create_task(router.run());await asyncio.sleep(.04)
    assert primary.opened==1 and local.opened==0
    await cancel(task)


async def test_second_fallback_and_future_call_recovery():
    health=HealthManager();events=[]
    primary=FakeProvider('gemini',failure=ConnectionError())
    first=FakeProvider('pipeline_groq',failure=ProviderFailure(Category.AUTH))
    second=FakeProvider('local')
    router=EngineRouter(EngineSettings(retries=0),state(),[('gemini',lambda:primary),('pipeline_groq',lambda:first),('local',lambda:second)],health,AsyncMock(side_effect=lambda e:events.append(e)))
    task=asyncio.create_task(router.run());await asyncio.wait_for(second.ready.wait(),1)
    assert primary.opened==1 and first.opened==1 and second.opened==1
    await cancel(task)
    health.providers['gemini'].retry_at=0
    recovered=FakeProvider('gemini')
    next_router=EngineRouter(EngineSettings(),state(),[('gemini',lambda:recovered),('local',lambda:second)],health,AsyncMock())
    task=asyncio.create_task(next_router.run());await asyncio.wait_for(recovered.ready.wait(),1)
    assert health.providers['gemini'].status=='HEALTHY'
    await cancel(task)


@pytest.mark.parametrize('value',[{}, {'action':'shell','message':'rm'}, {'action':'speak','message':''},
    {'action':'speak','message':'Hello','sql':'DROP'}, {'action':'end_call','message':'Bye','reason':'anything'},
    {'action':'consent','status':'maybe'}])
def test_model_actions_are_strict(value):
    with pytest.raises(ValueError):validate_action(value)


class LLM:
    ready=AsyncMock()
    async def stream(self,messages):
        self.messages=messages
        for part in ['{"action":"speak",','"message":"नमस्ते।"}\n']:
            yield part


async def test_local_stt_llm_tts_cooperate_and_complete_sentence_is_spoken():
    speech=SimpleNamespace(load=AsyncMock(),transcribe=AsyncMock(return_value='कल सुबह'),
        synthesize=AsyncMock(return_value=(b'\0\1'*480,24000)))
    llm=LLM();pipeline=LocalPipeline(EngineSettings(mode='local_only'),speech,llm)
    conversation=state();conversation.greeting_started=True
    await pipeline.open(conversation);await pipeline.recognize(b'\0'*320)
    events=[]
    while not pipeline.queue.empty():events.append(pipeline.queue.get_nowait())
    assert [e.speaker for e in events if e.kind=='transcript']==['caller','agent']
    speech.synthesize.assert_awaited_once_with('नमस्ते।','male')
    assert any(e.kind=='audio' and e.rate==24000 for e in events)
    assert any(e.kind=='turn_complete' for e in events)
    await pipeline.close()


@pytest.mark.parametrize('stage',['load','transcribe','synthesize'])
async def test_local_component_failures_are_reported(stage):
    speech=SimpleNamespace(load=AsyncMock(),transcribe=AsyncMock(return_value='Hello'),synthesize=AsyncMock(return_value=(b'\0'*320,24000)))
    getattr(speech,stage).side_effect=RuntimeError('private details')
    pipeline=LocalPipeline(EngineSettings(mode='local_only'),speech,LLM())
    if stage=='load':
        with pytest.raises(RuntimeError):await pipeline.open(state())
    else:
        pipeline.state=state();await pipeline.recognize(b'\0'*320)
        events=[]
        while not pipeline.queue.empty():events.append(pipeline.queue.get_nowait())
        assert any(isinstance(e,ProviderFailure) for e in events)
    await pipeline.close()


async def test_barge_in_clears_audio_even_after_generation_task_finished():
    speech=SimpleNamespace(synthesize=AsyncMock(return_value=(b'\0'*4800,24000)))
    pipeline=LocalPipeline(EngineSettings(mode='local_only'),speech,LLM());pipeline.state=state()
    await pipeline.action({'action':'speak','message':'Response'})
    pipeline.task=asyncio.create_task(asyncio.sleep(0));await pipeline.task
    for _ in range(4):await pipeline.send_audio(b'\xff\x07'*160)
    events=[]
    while not pipeline.queue.empty():events.append(pipeline.queue.get_nowait())
    assert any(e.kind=='interrupted' for e in events)
    assert not any(e.kind=='audio' for e in events)
    await pipeline.close()


async def test_pretty_printed_structured_actions_stream_safely():
    class Pretty(LLM):
        async def stream(self,messages):
            for chunk in ['{\n','"action":"speak",\n','"message":"नमस्ते।"\n','}\n']:yield chunk
    speech=SimpleNamespace(synthesize=AsyncMock(return_value=(b'\0'*480,24000)))
    pipeline=LocalPipeline(EngineSettings(mode='local_only'),speech,Pretty());pipeline.state=state()
    await pipeline.respond()
    speech.synthesize.assert_awaited_once_with('नमस्ते।','male')
    await pipeline.close()


async def test_completed_input_is_acknowledged_when_energy_endpoint_arrives_later():
    conversation=state();conversation.provider='gemini'
    router=EngineRouter(EngineSettings(),conversation,[],HealthManager(),AsyncMock())
    for _ in range(4):router.receive_audio(b'\xff\x07'*160)
    primary=FakeProvider('gemini',[Event('transcript',speaker='caller',text='Yes',turn='g0-input')])
    task=asyncio.create_task(router.observe(primary));await asyncio.sleep(.01)
    assert router.pending_ack
    for _ in range(30):router.receive_audio(b'\0'*320)
    assert not router.recent.snapshot() and not router.pending_ack
    await cancel(task)


@pytest.mark.parametrize('before_connection',[False,True])
async def test_controlled_fault_preserves_call_and_does_not_poison_global_health(before_connection):
    primary=FakeProvider('gemini');local=FakeProvider('local');health=HealthManager()
    conversation=state()
    router=EngineRouter(EngineSettings(fallback_provider='local'),conversation,[('gemini',lambda:primary),('local',lambda:local)],health,AsyncMock())
    if before_connection:router.initial_failure='quota_exhausted'
    task=asyncio.create_task(router.run())
    if not before_connection:
        await primary.ready.wait();await asyncio.sleep(.01)
        assert router.inject_failure('quota_exhausted')
    await asyncio.wait_for(local.ready.wait(),1)
    assert router.reason=='test_quota_exhausted'
    assert health.providers['gemini'].failures==0
    assert conversation.call_id=='one-call'
    await cancel(task)
