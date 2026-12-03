"""Adapter contract tests. Real ARM speech timings are in docs/speech-benchmark.json."""
import asyncio
import base64
import io
import json
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock
import pytest
from ai_engine.local.runtime import SpeechWorker
from ai_engine.local.llm import LocalLLM,NoRedirect
from ai_engine.metrics import distribution


class Values(list):
    def astype(self,dtype):
        if dtype=='<i2':return SimpleNamespace(tobytes=lambda:b'\0\1'*len(self))
        return self
    def __truediv__(self,value):return Values(x/value for x in self)
    def __mul__(self,value):return Values(x*value for x in self)


@pytest.fixture
def numpy(monkeypatch):
    fake=SimpleNamespace(float32='float32',frombuffer=lambda value,dtype:Values([1]*(len(value)//2)),
                         zeros=lambda size,dtype:Values([0]*size),clip=lambda audio,a,b:Values(audio))
    monkeypatch.setitem(sys.modules,'numpy',fake);return fake


def test_stt_adapter_uses_audited_int8_threads_and_16khz_resampling(tmp_path,monkeypatch,numpy):
    from ai_engine.local.stt import IndicLekhan
    for name in ['tokens.txt','encoder.int8.onnx','decoder.int8.onnx','joiner-hi.int8.onnx']:(tmp_path/name).write_bytes(b'model-fixture')
    accepted=[]
    stream=SimpleNamespace(accept_waveform=lambda rate,values:accepted.append((rate,len(values))),input_finished=Mock())
    rec=SimpleNamespace(create_stream=lambda:stream,is_ready=lambda stream:False,get_result=lambda stream:'hi> नमस्ते')
    construct=Mock(return_value=rec)
    monkeypatch.setitem(sys.modules,'sherpa_onnx',SimpleNamespace(OnlineRecognizer=SimpleNamespace(from_transducer=construct)))
    model=IndicLekhan(tmp_path)
    assert model.transcribe(b'\0'*320)=='नमस्ते'
    assert all(rate==16000 for rate,length in accepted)
    assert accepted[-1][1]==5120
    assert construct.call_args.kwargs['num_threads']==1
    assert construct.call_args.kwargs['encoder'].endswith('encoder.int8.onnx')


def test_missing_stt_assets_do_not_trigger_download(tmp_path,monkeypatch,numpy):
    from ai_engine.local.stt import IndicLekhan
    monkeypatch.setitem(sys.modules,'sherpa_onnx',SimpleNamespace())
    with pytest.raises(FileNotFoundError):IndicLekhan(tmp_path)


def test_tts_preserves_male_voice_steps_and_optimized_flow(tmp_path,monkeypatch,numpy):
    from ai_engine.local.tts import IndicTiny
    (tmp_path/'config.json').write_text('{}');flow=tmp_path/'flow_decoder_int8.onnx';flow.write_bytes(b'fixture')
    model=SimpleNamespace(sample_rate=24000,voices={'male':'hi_M','female':'hi_F'},sessions={},synthesize=Mock(return_value=Values([.1]*480)))
    create=Mock(return_value=model);session=Mock(return_value='optimized-session')
    monkeypatch.setitem(sys.modules,'indic_tiny_tts',SimpleNamespace(TinyTTSOnnx=SimpleNamespace(from_pretrained=create)))
    monkeypatch.setitem(sys.modules,'onnxruntime',SimpleNamespace(SessionOptions=lambda:SimpleNamespace(),GraphOptimizationLevel=SimpleNamespace(ORT_ENABLE_ALL=1),InferenceSession=session))
    adapter=IndicTiny(tmp_path,str(flow));pcm,rate=adapter.synthesize('नमस्ते','male')
    assert rate==24000 and len(pcm)==960 and model.n_timesteps==4
    assert model.sessions['flow_decoder']=='optimized-session'
    assert create.call_args.kwargs['threads']==1
    assert model.synthesize.call_args.kwargs=={'voice':'male','speed':1.0,'seed':42}
    with pytest.raises(ValueError):adapter.synthesize('Hello','unknown')


def test_worker_protocol_rejects_untrusted_operations_and_redacts_failures(monkeypatch):
    from ai_engine.local import worker,stt,tts
    class STT:
        def __init__(self,*args):pass
        def transcribe(self,pcm):return 'Recognized'
    class TTS:
        rate=24000;voices=['male','female']
        def __init__(self,*args):pass
        def synthesize(self,*args):return b'\0\1'*20,self.rate
    monkeypatch.setattr(stt,'IndicLekhan',STT);monkeypatch.setattr(tts,'IndicTiny',TTS)
    monkeypatch.setenv('LOCAL_STT_PATH','test-stt');monkeypatch.setenv('LOCAL_TTS_PATH','test-tts')
    requests=[{'op':'load'},{'op':'stt','audio':base64.b64encode(b'\0'*320).decode()},
              {'op':'tts','text':'नमस्ते'},{'op':'shell','command':'private-shell-value'},
              {'op':'stt','audio':base64.b64encode(b'\0'*240002).decode()},
              {'op':'tts','text':'x'*601}]
    output=io.StringIO();monkeypatch.setattr(sys,'stdin',io.StringIO(''.join(json.dumps(r)+'\n' for r in requests)));monkeypatch.setattr(sys,'stdout',output)
    worker.main();rows=[json.loads(line) for line in output.getvalue().splitlines()]
    assert rows[0]['ready'] and rows[1]['text']=='Recognized' and rows[2]['rate']==24000
    assert all(row=={'error':'ValueError'} for row in rows[3:])
    assert 'private-shell-value' not in output.getvalue()


class Process:
    def __init__(self):
        self.returncode=None;self.body=None;self.writes=[];self.killed=False
        self.stdin=SimpleNamespace(write=self.write,drain=AsyncMock())
        self.stdout=SimpleNamespace(readline=self.readline)
    def write(self,data):self.body=json.loads(data);self.writes.append(self.body)
    async def readline(self):
        op=self.body['op'];await asyncio.sleep(0)
        return (json.dumps({'load':{'ready':True},'stt':{'text':'Hello'},'tts':{'audio':base64.b64encode(b'\0'*320).decode(),'rate':24000}}[op])+'\n').encode()
    def kill(self):self.killed=True;self.returncode=-1
    async def wait(self):self.returncode=-1;return -1


async def test_speech_rpc_uses_separate_offline_process_and_closes(monkeypatch):
    process=Process();spawn=AsyncMock(return_value=process)
    monkeypatch.setattr(asyncio,'create_subprocess_exec',spawn)
    runtime=SpeechWorker();assert await runtime.load()
    assert await runtime.transcribe(b'\0'*320)=='Hello'
    assert await runtime.synthesize('Hello','male')==(b'\0'*320,24000)
    assert spawn.call_args.kwargs['env']['HF_HUB_OFFLINE']=='1'
    assert 'shell' not in spawn.call_args.kwargs
    await runtime.close();assert process.killed and not runtime.pending


async def test_cancelled_inference_cannot_overlap_or_leave_worker_alive(monkeypatch):
    process=Process();monkeypatch.setattr(asyncio,'create_subprocess_exec',AsyncMock(return_value=process))
    runtime=SpeechWorker();await runtime.load()
    started=asyncio.Event()
    async def block():started.set();await asyncio.Event().wait()
    process.stdout.readline=block
    task=asyncio.create_task(runtime.transcribe(b'\0'*320));await started.wait();task.cancel()
    await asyncio.gather(task,return_exceptions=True)
    await runtime.close()
    assert process.killed and not runtime.pending


async def test_sse_text_generation_parses_deltas_and_closes_stream(monkeypatch):
    model=LocalLLM();requests=[]
    def request(messages,stream):
        requests.append((messages,stream))
        return io.BytesIO(b'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\ndata: {"choices":[{"delta":{"content":" world"}}]}\n\ndata: [DONE]\n')
    monkeypatch.setattr(model,'_request',request)
    result=[part async for part in model.stream([{'role':'user','content':'Test'}])]
    assert result==['Hello',' world'] and requests[0][1] is True


async def test_streaming_provider_error_is_not_hidden(monkeypatch):
    model=LocalLLM()
    def fail(*args):raise ConnectionError('connection failed')
    monkeypatch.setattr(model,'_request',fail)
    with pytest.raises(ConnectionError):
        async for _ in model.stream([]):pass


def test_local_summary_requires_evidence_and_nonempty_model_response(monkeypatch):
    model=LocalLLM();seen=[]
    def request(messages,stream=False):
        seen.extend(messages);return io.BytesIO(json.dumps({'choices':[{'message':{'content':'Supported details'}}]}).encode())
    monkeypatch.setattr(model,'_request',request)
    assert model.summarize([{'speaker':'caller','message':'Tomorrow'}])=='Supported details'
    assert 'Tomorrow' in seen[-1]['content']
    model.probe()


def test_local_redirects_are_rejected():
    with pytest.raises(ValueError):NoRedirect().redirect_request(None,None,302,'redirect',{},'https://external.example')


def test_benchmark_percentiles_are_actual_order_statistics():
    result=distribution([4,1,2,3,5])
    assert result=={'samples':5,'min':1,'mean':3,'median':3,'p95':5,'p99':5,'max':5}
    assert distribution([])=={'samples':0}
