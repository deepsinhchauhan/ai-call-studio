import asyncio
import struct
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
import bridge_hooks
from bridge_control import SilenceTracker,drain_and_terminate


def test_new_session_keeps_telephony_uuid():
    session=uuid.uuid4()
    assert bridge_hooks.StudioCall(session).id==str(session)
    legacy=uuid.UUID('550e8400-e29b-41d4-a716-446655440000')
    with pytest.raises(ValueError,match='registered per-call UUID'):
        bridge_hooks.StudioCall(legacy)


async def test_transcript_retry_and_finish_order(monkeypatch):
    sent=[]; attempts=0
    async def request(path,body):
        nonlocal attempts
        sent.append((path,body))
        if path.endswith('/events'):
            attempts+=1
            if attempts<3:raise OSError('temporary failure')
        return {}
    monkeypatch.setattr(bridge_hooks,'request',request)
    monkeypatch.setattr(bridge_hooks.asyncio,'sleep',AsyncMock())
    call=bridge_hooks.StudioCall(uuid.uuid4());await call.start()
    call.add('caller','hello');call.add('agent','hi')
    await call.finish('ended','objective_complete')
    assert attempts==3 and not call.failed
    assert [event['seq'] for event in sent[-2][1]['events']]==[1,2]
    assert sent[-1][0].endswith('/finish')
    assert sent[-1][1]['hangup_reason']=='objective_complete'


async def test_failed_transcript_delivery_marks_error(monkeypatch):
    sent=[]
    async def request(path,body):
        if path.endswith('/events'):raise OSError('unavailable')
        sent.append((path,body));return {}
    monkeypatch.setattr(bridge_hooks,'request',request)
    monkeypatch.setattr(bridge_hooks.asyncio,'sleep',AsyncMock())
    call=bridge_hooks.StudioCall(uuid.uuid4());await call.start();call.add('caller','hello')
    await call.finish('ended')
    assert call.failed and sent[-1][1]['status']=='error'


@pytest.mark.parametrize('error',[TimeoutError('response lost'),ValueError('registration rejected')])
async def test_failed_start_cannot_finalize_an_unclaimed_call(monkeypatch,error):
    sent=[]
    async def request(path,body):
        if not path:raise error
        sent.append((path,body));return {}
    monkeypatch.setattr(bridge_hooks,'request',request)
    call=bridge_hooks.StudioCall(uuid.uuid4())
    with pytest.raises(type(error)):await call.start()
    await call.finish('error','bridge_error')
    assert sent==[] and not call.registered


class Writer:
    def __init__(self):self.packets=[];self.closed=False
    def write(self,data):self.packets.append(data)
    async def drain(self):pass
    def close(self):self.closed=True
    async def wait_closed(self):pass


async def test_farewell_drains_before_termination():
    queue=asyncio.Queue();queue.put_nowait(b'audio');writer=Writer()
    task=asyncio.create_task(drain_and_terminate(queue,writer,timeout=1,tail=0))
    await asyncio.sleep(.01)
    assert not writer.packets
    assert queue.get_nowait()==b'audio';queue.task_done()
    await task
    assert writer.packets==[b'\x00\x00\x00']


async def test_drain_timeout_is_bounded():
    queue=asyncio.Queue();queue.put_nowait(b'audio');writer=Writer()
    await drain_and_terminate(queue,writer,timeout=.01,tail=0)
    assert writer.packets==[b'\x00\x00\x00']


def test_silence_warning_once_and_caller_resets_it():
    silence=SilenceTracker(30,60,now=0)
    assert silence.action(29) is None
    assert silence.action(30)=='warn'
    assert silence.action(40) is None
    silence.activity(45)
    assert silence.action(60) is None
    assert silence.action(75)=='warn'
    assert silence.action(105)=='hangup'
    assert SilenceTracker(now=0).action(1000) is None
    with pytest.raises(ValueError):SilenceTracker(60,30)


def test_warning_only_never_hangs_up():
    tracker=SilenceTracker(10,0,now=0)
    assert tracker.action(10)=='warn'
    assert tracker.action(1000) is None


@pytest.mark.parametrize('manual',[False,True])
@pytest.mark.parametrize('interrupted',[False,True])
async def test_actual_bridge_end_call_and_cleanup(monkeypatch,manual,interrupted):
    import live_gemini_studio as bridge
    writer=Writer();reader=asyncio.StreamReader()
    session_id=uuid.uuid4()
    reader.feed_data(struct.pack('!BH',1,16)+session_id.bytes)
    studio=SimpleNamespace(id=str(session_id),start=AsyncMock(return_value={
        'system_instruction':'Be helpful','language':'English','greeting':'Ask consent'}),
        add=lambda *args:None,control=AsyncMock(return_value={'hangup_requested':manual}),finish=AsyncMock())
    monkeypatch.setattr(bridge,'StudioCall',lambda _:studio)
    async def receive():
        if interrupted:
            yield SimpleNamespace(tool_call=None,server_content=SimpleNamespace(
                input_transcription=None,output_transcription=None,interrupted=False,turn_complete=False,
                model_turn=SimpleNamespace(parts=[SimpleNamespace(inline_data=SimpleNamespace(data=b'\x7f\x7f'*480))])))
            yield SimpleNamespace(tool_call=None,server_content=SimpleNamespace(
                input_transcription=None,output_transcription=None,interrupted=True,turn_complete=False,model_turn=None))
        if manual:
            # Wait until monitor_control has requested a farewell.
            while len(session.send_realtime_input.await_args_list)<2:await asyncio.sleep(.01)
        else:
            yield SimpleNamespace(tool_call=SimpleNamespace(function_calls=[SimpleNamespace(
                id='tool1',name='end_call',args={'reason':'consent_refused'})]),server_content=None)
        yield SimpleNamespace(tool_call=None,server_content=SimpleNamespace(
            input_transcription=None,output_transcription=None,interrupted=False,turn_complete=True,
            model_turn=SimpleNamespace(parts=[SimpleNamespace(inline_data=SimpleNamespace(data=b'\x01\x00'*480))])))
        await asyncio.Event().wait()
    session=SimpleNamespace(receive=receive,send_tool_response=AsyncMock(),send_realtime_input=AsyncMock())
    class Connection:
        async def __aenter__(self):return session
        async def __aexit__(self,*args):pass
    monkeypatch.setattr(bridge,'client',SimpleNamespace(aio=SimpleNamespace(live=SimpleNamespace(connect=lambda **kw:Connection()))))
    await asyncio.wait_for(bridge.handle_call(reader,writer),3)
    assert writer.closed and not bridge.active_call
    assert writer.packets[-1]==b'\x00\x00\x00'
    assert any(packet[0]==0x10 for packet in writer.packets[:-1])
    if interrupted:
        assert not any(b'\x7f\x7f' in packet[3:] for packet in writer.packets if packet[0]==0x10)
    studio.finish.assert_awaited_once_with('ended','dashboard_requested' if manual else 'consent_refused','unknown' if manual else 'refused')


async def test_invalid_handshake_releases_single_call_guard():
    import live_gemini_studio as bridge
    writer=Writer();reader=asyncio.StreamReader();reader.feed_data(b'\x10\x00\x01')
    await bridge.handle_call(reader,writer)
    assert writer.closed and not bridge.active_call


async def test_gemini_connection_failure_finalizes_call(monkeypatch):
    import live_gemini_studio as bridge
    reader=asyncio.StreamReader();writer=Writer();session=uuid.uuid4()
    reader.feed_data(struct.pack('!BH',1,16)+session.bytes)
    studio=SimpleNamespace(id=str(session),start=AsyncMock(return_value={
        'system_instruction':'Helpful','greeting':'Consent','language':'English','engine':{'mode':'gemini_only','retries':0}}),finish=AsyncMock())
    monkeypatch.setattr(bridge,'StudioCall',lambda _:studio)
    def fail(**kwargs):raise ConnectionError('provider offline')
    monkeypatch.setattr(bridge,'client',SimpleNamespace(aio=SimpleNamespace(live=SimpleNamespace(connect=fail))))
    monkeypatch.setattr('ai_engine.call_session.CallSession.asset',AsyncMock())
    await bridge.handle_call(reader,writer)
    assert writer.closed and not bridge.active_call
    studio.finish.assert_awaited_once_with('error','connection_failed','unknown')
