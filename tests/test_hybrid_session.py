import asyncio
import struct
import time
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock
import pytest
import ai_engine.call_session as module
from ai_engine.base import Event
from ai_engine.conversation import Conversation
from ai_engine.health import HealthManager,ProviderFailure,Category
from ai_engine.settings import EngineSettings


class Writer:
    def __init__(self):self.packets=[];self.closed=False
    def write(self,value):
        assert not self.closed;self.packets.append(value)
    async def drain(self):pass
    def close(self):self.closed=True
    async def wait_closed(self):pass


class Studio:
    def __init__(self,settings=None,elapsed=0):
        self.id=str(uuid.uuid4());self.rows=[];self.metadata=[];self.deliveries=[];self.corrections=[]
        self.config=settings or EngineSettings(fallback_provider='local',retries=0)
        self.elapsed=elapsed;self.finish=AsyncMock()
    async def start(self):return {'system_instruction':'Arrange delivery','greeting':'Ask consent','language':'Hindi','engine':self.config.model_dump(),'call':{'elapsed_seconds':self.elapsed,'objective':'Delivery'}}
    def add(self,speaker,text,**metadata):
        self.rows.append({'seq':len(self.rows)+1,'speaker':speaker,'message':text,**metadata});return len(self.rows)
    def engine(self,payload):self.metadata.append(payload)
    def delivery(self,*args):self.deliveries.append(args)
    def correct(self,*args):self.corrections.append(args)
    async def control(self):return {}


def session(studio):
    reader=asyncio.StreamReader();writer=Writer()
    reader.feed_data(struct.pack('!BH',1,16)+uuid.UUID(studio.id).bytes)
    speech=SimpleNamespace(close=AsyncMock(),cancel_pending=AsyncMock())
    return module.CallSession(reader,writer,lambda _:studio,speech,HealthManager(),Mock(side_effect=AssertionError('No actual Gemini'))),reader,writer


async def test_same_phone_session_continues_after_actual_mocked_provider_failure(monkeypatch):
    studio=Studio();call,reader,writer=session(studio);opened=[];closed=[];context=[]
    class Primary:
        name='gemini'
        def __init__(self,*args):pass
        async def open(self,state):opened.append('gemini')
        async def send_audio(self,pcm):pass
        async def events(self):
            yield Event('transcript',text='My name is Asha',speaker='caller',turn='g0-input')
            yield Event('transcript',text='Which day?',speaker='agent',turn='g0')
            yield Event('audio',audio=b'\x10\0'*480,rate=24000,turn='g0')
            await asyncio.sleep(.05)
            raise ProviderFailure(Category.QUOTA)
        async def close(self):closed.append('gemini')
    class Local:
        name='local'
        def __init__(self,*args,**kw):pass
        async def open(self,state):
            assert not writer.closed
            context.append(state.context());opened.append('local')
        async def send_audio(self,pcm):pass
        async def events(self):
            yield Event('end_call',data={'reason':'objective_complete'})
            yield Event('transcript',text='Thank you Asha. Goodbye.',speaker='agent',turn='l1')
            yield Event('audio',audio=b'\x20\0'*480,rate=24000,turn='l1')
            yield Event('turn_complete',turn='l1')
            await asyncio.Event().wait()
        async def close(self):closed.append('local')
    monkeypatch.setattr(module,'GeminiLive',Primary);monkeypatch.setattr(module,'LocalPipeline',Local)
    monkeypatch.setattr(module.CallSession,'asset',AsyncMock())
    await asyncio.wait_for(call.run(),2)
    assert opened==['gemini','local'] and closed==['gemini','local']
    assert context[0]['history'][0]['text']=='My name is Asha'
    assert context[0]['greeting_already_started']
    assert context[0]['history'][1]['delivery']=='interrupted'
    assert studio.id==call.state.call_id and len(call.state.switches)==1
    assert studio.finish.await_count==1
    assert [row['seq'] for row in studio.rows]==[1,2,3]
    assert (3,'transmitted') in studio.deliveries
    assert writer.packets.count(b'\0\0\0')==1 and writer.closed
    assert all(len(p)==323 for p in writer.packets if p[0]==0x10)
    assert len(call.router.metrics['local_playback_queue_ms'])==1


@pytest.mark.parametrize('choice,expected',[(b'2','refused'),(b'1','granted')])
async def test_keypad_consent_precedes_any_provider(monkeypatch,choice,expected):
    monkeypatch.setenv('AUDIOSOCKET_DTMF_VERIFIED','1')
    studio=Studio(EngineSettings(mode='gemini_only',require_pre_ai_consent=True,retries=0));call,reader,writer=session(studio)
    reader.feed_data(struct.pack('!BH',3,1)+choice)
    monkeypatch.setattr(module.CallSession,'asset',AsyncMock())
    connected=[]
    class Primary:
        def __init__(self,*a):pass
        async def open(self,state):
            assert state.consent=='granted';connected.append(True)
        async def send_audio(self,pcm):pass
        async def close(self):pass
        async def events(self):
            yield Event('end_call',data={'reason':'objective_complete'})
            yield Event('turn_complete',turn='done')
            await asyncio.Event().wait()
    monkeypatch.setattr(module,'GeminiLive',Primary)
    await asyncio.wait_for(call.run(),2)
    assert call.state.consent==expected
    assert bool(connected)==(choice==b'1')
    assert not call.router.recent.snapshot()
    assert writer.closed


async def test_original_deadline_is_not_reset_by_router_initialization(monkeypatch):
    studio=Studio(elapsed=301);call,reader,writer=session(studio)
    await asyncio.wait_for(call.run(),1)
    assert writer.closed and b'\0\0\0' in writer.packets
    studio.finish.assert_awaited_once_with('ended','max_duration','unknown')


async def test_interrupt_clears_stale_frames_and_preserves_partial_delivery():
    studio=Studio();call,_,_=session(studio);call.studio=studio;call.state=Conversation(studio.id,'Purpose','Greeting')
    turn=call.state.add(Event('transcript',speaker='agent',text='Unheard response',turn='g0'),'gemini');turn.seq=1
    await call.enqueue(b'x'*320,'g0','gemini')
    call.buffer.extend(b'x'*20)
    await call.event(Event('interrupted'))
    assert call.playback.empty() and not call.buffer
    assert turn.delivery=='interrupted' and studio.deliveries==[(1,'interrupted')]


async def test_partial_caller_recovery_reuses_original_transcript_sequence():
    from ai_engine.router import EngineRouter
    conversation=Conversation('same-call','Instructions','Greeting')
    original=conversation.add(Event('transcript',text='My name is',speaker='caller',turn='g0',data={'incomplete':True}),'gemini');original.seq=1
    studio=Studio();call,_,_=session(studio);call.studio=studio;call.state=conversation
    class Local:
        async def events(self):
            yield Event('transcript',speaker='caller',text='My name is Asha',turn='l0',data={'replace_partial':True})
    router=EngineRouter(EngineSettings(),conversation,[],HealthManager(),call.event)
    conversation.provider='local'
    with pytest.raises(ProviderFailure):await router.observe(Local())
    assert len(conversation.history)==1
    assert conversation.history[0].text=='My name is Asha'
    assert studio.corrections==[(1,'My name is Asha','local','l0')]
    assert not studio.rows


def test_announcements_are_pre_generated_local_telephone_pcm():
    import wave
    for name in ['unavailable','transition','consent']:
        with wave.open(str(module.ASSETS/(name+'.wav')),'rb') as wav:
            assert (wav.getframerate(),wav.getnchannels(),wav.getsampwidth())==(8000,1,2)
            assert 0<wav.getnframes()<8000*30
