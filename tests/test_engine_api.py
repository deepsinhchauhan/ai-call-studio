import json
from types import SimpleNamespace
from unittest.mock import Mock,AsyncMock
import pytest
from fastapi.testclient import TestClient
import app
from conftest import Cursor
from ai_engine.settings import EngineSettings,LLMProfile
from ai_engine.secrets import read_key,store_key
from ai_engine.http_client import validate_base_url,PublicHTTPSConnection
from ai_engine.local.llm import local_url
from ai_engine.summary import summarize

client=TestClient(app.app)
ADMIN={'Authorization':'Bearer test-admin-only'}
ENGINE={'Authorization':'Bearer test-engine-only'}
ID='12345678-1234-4234-8234-123456789abc'


@pytest.mark.parametrize('method,path',[('GET','/api/engine'),('GET','/api/engine/gemini-models'),
    ('POST','/api/engine/test'),('POST','/api/engine/credentials'),('GET','/api/engine/models/groq'),
    ('GET','/internal/engine/config'),('POST',f'/internal/calls/{ID}/engine'),('POST',f'/internal/calls/{ID}/delivery')])
def test_engine_routes_are_protected(method,path):
    assert client.request(method,path,json={} if method=='POST' else None).status_code==401


@pytest.fixture
def configured(monkeypatch,tmp_path):
    monkeypatch.setenv('LLM_SECRET_FILE',str(tmp_path/'secrets/llm.json'))
    monkeypatch.delenv('GROQ_API_KEY',raising=False)
    cfg=EngineSettings()
    monkeypatch.setattr(app,'settings',lambda:{'system_instruction':'Help','greeting':'Consent','language':'Hindi','engine':cfg.model_dump()})
    return cfg


def test_keys_write_only_bound_to_url_and_settings_are_secret_free(configured):
    result=client.post('/api/engine/credentials',headers=ADMIN,json={'profile_id':'groq','api_key':'private-test-value'})
    assert result.json()=={'configured':True}
    assert read_key('groq','https://api.groq.com/openai/v1')=='private-test-value'
    assert not read_key('groq','https://another.example/v1')
    info=client.get('/api/engine',headers=ADMIN)
    assert info.json()['credentials']['groq'] is True
    assert 'private-test-value' not in info.text+client.get('/api/settings',headers=ADMIN).text


def test_invalid_key_validation_never_echoes_secret(configured):
    result=client.post('/api/engine/credentials',headers=ADMIN,json={'profile_id':'groq','api_key':'private secret bad whitespace'})
    assert result.status_code==422 and 'private secret' not in result.text


def test_gemini_key_is_also_write_only(configured):
    response=client.post('/api/engine/credentials',headers=ADMIN,json={'profile_id':'gemini','api_key':'gemini-test-key'})
    assert response.json()=={'configured':True}
    assert read_key('gemini','https://generativelanguage.googleapis.com')=='gemini-test-key'
    assert 'gemini-test-key' not in client.get('/api/engine',headers=ADMIN).text


def test_custom_provider_and_model_settings_persist(database):
    settings=EngineSettings(llm_profiles=[LLMProfile(id='custom',name='My provider',base_url='https://inference.example/v1',model='chosen-model'),LLMProfile(id='local',name='Local',kind='local',base_url='')],fallback_provider='custom',max_call_seconds=120)
    cursor=Cursor();database(cursor)
    response=client.put('/api/settings',headers=ADMIN,json={'system_instruction':'Keep brief','greeting':'Ask consent','language':'Hindi','engine':settings.model_dump()})
    assert response.status_code==200
    saved=json.loads(cursor.queries[0][1][0])
    assert saved['engine']['fallback_provider']=='custom' and saved['engine']['max_call_seconds']==120


@pytest.mark.parametrize('url',['http://api.example/v1','https://localhost/v1','https://127.0.0.1/v1',
    'https://169.254.169.254/latest','https://user:secret@example.com/v1','https://example.com:8765/v1','https://example.com/v1?token=bad'])
def test_external_endpoint_restrictions(url):
    with pytest.raises(ValueError):validate_base_url(url)


def test_dns_private_address_rejected_at_connection(monkeypatch):
    monkeypatch.setattr('socket.getaddrinfo',lambda *a,**kw:[(2,1,6,'',('127.0.0.1',443))])
    with pytest.raises(ValueError):PublicHTTPSConnection('public.example').connect()


@pytest.mark.parametrize('url',['https://api.groq.com/openai/v1/chat/completions','http://localhost:8089/v1/chat/completions','http://169.254.169.254/'])
def test_local_only_client_cannot_send_to_cloud(monkeypatch,url):
    monkeypatch.setenv('LOCAL_LLM_URL',url)
    with pytest.raises(ValueError):local_url()


async def test_local_only_summary_never_calls_gemini_or_groq(monkeypatch):
    import ai_engine.summary as module
    fake=SimpleNamespace(model='self-hosted',summarize=Mock(return_value='Supported facts'))
    monkeypatch.setattr(module,'text_provider',lambda *a:fake)
    gemini=Mock(side_effect=AssertionError('No cloud'))
    assert summarize([{'speaker':'caller','message':'Hello'}],EngineSettings(mode='local_only'),gemini)==('Supported facts','local','self-hosted')
    gemini.assert_not_called()


def test_summary_falls_back_and_records_actual_provider(monkeypatch):
    import ai_engine.summary as module
    monkeypatch.setattr(module,'text_provider',lambda *a:SimpleNamespace(model='chosen',summarize=lambda rows:'Local speech plus cloud summary'))
    result=summarize([{'message':'facts'}],EngineSettings(),Mock(side_effect=RuntimeError()))
    assert result[1:] == ('groq','chosen')


def test_summary_defers_while_call_is_active(database):
    cursor=Cursor();database(Cursor({'active_calls':1}),cursor)
    app.summary_job(ID)
    assert "summary_status='pending'" in cursor.queries[0][0]


def test_connection_button_uses_draft_profile_and_hides_error(configured,monkeypatch):
    fake=SimpleNamespace(key='',ready=AsyncMock(),probe=Mock())
    monkeypatch.setattr(app,'CompatibleLLM',lambda profile:fake)
    cfg=configured.model_copy(deep=True);cfg.llm_profiles[0].model='chosen'
    body={'profile_id':'groq','engine':cfg.model_dump(),'api_key':'new-test-key'}
    response=client.post('/api/engine/test',headers=ADMIN,json=body)
    assert response.json()['ok'] is True and fake.key=='new-test-key'
    assert 'new-test-key' not in response.text
    fake.probe.side_effect=RuntimeError('private new-test-key response')
    response=client.post('/api/engine/test',headers=ADMIN,json=body)
    assert response.json()['ok'] is False and 'new-test-key' not in response.text


def test_gemini_connection_button_tests_live_model(configured,monkeypatch):
    calls=[]
    class Connection:
        async def __aenter__(self):return object()
        async def __aexit__(self,*a):pass
    fake=SimpleNamespace(aio=SimpleNamespace(live=SimpleNamespace(connect=lambda **kw:(calls.append(kw) or Connection()))),close=Mock())
    monkeypatch.setattr(app.genai,'Client',lambda **kw:fake)
    response=client.post('/api/engine/test',headers=ADMIN,json={'profile_id':'gemini','engine':configured.model_dump(),'api_key':'temporary-key'})
    assert response.json()['ok'] is True
    assert calls[0]['model']=='gemini-3.8-live' and calls[0]['config']['response_modalities']==['AUDIO']
    fake.close.assert_called_once()


def test_live_model_discovery_excludes_text_only_models(configured,monkeypatch):
    fake=SimpleNamespace(models=SimpleNamespace(list=lambda **kw:[SimpleNamespace(name='models/gemini-other-live',supported_actions=['bidiGenerateContent']),SimpleNamespace(name='models/gemini-text',supported_actions=['generateContent'])]),close=Mock())
    monkeypatch.setattr(app.genai,'Client',lambda **kw:fake)
    response=client.get('/api/engine/gemini-models',headers=ADMIN)
    assert response.json()['models']==['gemini-3.8-live','gemini-other-live']


def test_engine_events_are_idempotent_and_not_transcript(database):
    cursor=Cursor();database(cursor)
    body={'revision':2,'engine_mode':'auto','engine_config':EngineSettings().model_dump(),'initial_provider':'gemini','final_provider':'pipeline_groq','engine_status':'active','failover_reason':'rate_limited'}
    assert client.post(f'/internal/calls/{ID}/engine',headers=ENGINE,json=body).status_code==200
    assert 'engine_revision<' in cursor.queries[0][0] and 'transcripts' not in cursor.queries[0][0]


@pytest.mark.parametrize('samples',['<span id="metric-marker">marker</span>','3',True,-1,2147483648,{}])
def test_engine_rejects_non_numeric_or_invalid_metric_counts(samples):
    body={'revision':1,'engine_mode':'auto','engine_config':EngineSettings().model_dump(),
          'engine_status':'active','engine_metrics':{'latency':{'samples':samples,'mean':1,'p95':1}}}
    assert client.post(f'/internal/calls/{ID}/engine',headers=ENGINE,json=body).status_code==422


def test_engine_accepts_and_serializes_numeric_metric_records(database):
    import json
    c=Cursor();database(c)
    body={'revision':1,'engine_mode':'auto','engine_config':EngineSettings().model_dump(),
          'engine_status':'active','engine_metrics':{'latency':{'samples':3,'mean':1.5,'p95':2}}}
    assert client.post(f'/internal/calls/{ID}/engine',headers=ENGINE,json=body).status_code==200
    metrics=json.loads(c.queries[0][1][7])
    assert metrics['latency']['samples']==3 and metrics['latency']['mean']==1.5


@pytest.mark.parametrize('changes',[{'max_call_seconds':301},{'silence_warning_seconds':30,'silence_hangup_seconds':20},{'fallback_provider':'missing'},{'secondary_provider':'groq'}])
def test_invalid_preferences_are_rejected(changes):
    with pytest.raises(ValueError):EngineSettings(**changes)


def test_local_profile_cannot_be_redefined_as_cloud():
    with pytest.raises(ValueError):LLMProfile(id='local',name='Fake local',kind='openai_compatible',base_url='https://api.groq.com/openai/v1')


@pytest.mark.parametrize('field',['gemini_model','summary_gemini_model'])
def test_flash_models_are_configurable_when_explicitly_chosen(field):
    assert getattr(EngineSettings(**{field:'gemini-3.8-flash'}),field)=='gemini-3.8-flash'


def test_website_summary_defaults_to_live_even_with_legacy_environment(monkeypatch,database):
    monkeypatch.setenv('SUMMARY_MODEL','gemini-3.8-flash')
    database(Cursor({'config':json.dumps(app.DEFAULT)}))
    assert app.settings()['engine']['summary_gemini_model']=='gemini-3.8-live'


async def test_summary_uses_native_live_session_and_output_transcription():
    from ai_engine.summary import gemini_live_summary
    received=[]
    async def receive():
        yield SimpleNamespace(server_content=SimpleNamespace(output_transcription=SimpleNamespace(text='Purpose: '),turn_complete=False,model_turn=SimpleNamespace(parts=[b'audio-discarded'])))
        yield SimpleNamespace(server_content=SimpleNamespace(output_transcription=SimpleNamespace(text='delivery tomorrow.'),turn_complete=True))
    session=SimpleNamespace(send_realtime_input=AsyncMock(),receive=receive)
    class Connection:
        async def __aenter__(self):return session
        async def __aexit__(self,*a):pass
    fake=SimpleNamespace(aio=SimpleNamespace(live=SimpleNamespace(connect=lambda **kw:(received.append(kw) or Connection()))))
    result=await gemini_live_summary(fake,[{'speaker':'caller','message':'Tomorrow'}],'gemini-3.8-live')
    assert result=='Purpose: delivery tomorrow.'
    assert received[0]['model']=='gemini-3.8-live'
    assert received[0]['config']['response_modalities']==['AUDIO']
    assert 'output_audio_transcription' in received[0]['config']
    assert 'Tomorrow' in session.send_realtime_input.call_args.kwargs['text']


async def test_summary_never_uses_incomplete_live_output_as_finished_summary():
    from ai_engine.summary import gemini_live_summary
    async def receive():
        yield SimpleNamespace(server_content=SimpleNamespace(output_transcription=SimpleNamespace(text='Unfinished'),turn_complete=False))
    class Connection:
        async def __aenter__(self):return SimpleNamespace(send_realtime_input=AsyncMock(),receive=receive)
        async def __aexit__(self,*a):pass
    fake=SimpleNamespace(aio=SimpleNamespace(live=SimpleNamespace(connect=lambda **kw:Connection())))
    with pytest.raises(RuntimeError):await gemini_live_summary(fake,[],'gemini-3.8-live')


def test_explicit_flash_summary_uses_text_api(monkeypatch,database):
    monkeypatch.setattr(app,'transcript',lambda _: [{'message':'Tomorrow'}])
    generate=Mock(return_value=SimpleNamespace(text='Text-model summary'))
    monkeypatch.setattr(app.genai,'Client',lambda **kw:SimpleNamespace(models=SimpleNamespace(generate_content=generate)))
    monkeypatch.setattr(app,'gemini_live_summary',AsyncMock(side_effect=AssertionError('Text models need the text endpoint')))
    preferences=EngineSettings(summary_gemini_model='gemini-3.8-flash')
    result=Cursor();database(Cursor({'active_calls':0,'engine_config':preferences.model_dump()}),result)
    app.summary_job(ID)
    assert generate.call_args.kwargs['model']=='gemini-3.8-flash'
    assert result.queries[0][1]==('Text-model summary','gemini','gemini-3.8-flash',ID)
    app.gemini_live_summary.assert_not_called()


def test_summary_connection_test_uses_selected_text_model(configured,monkeypatch):
    generate=Mock(return_value=SimpleNamespace(text='OK'))
    monkeypatch.setattr(app.genai,'Client',lambda **kw:SimpleNamespace(models=SimpleNamespace(generate_content=generate)))
    cfg=configured.model_copy(update={'summary_gemini_model':'gemini-3.8-flash'})
    response=client.post('/api/engine/test',headers=ADMIN,json={'profile_id':'gemini','purpose':'summary','engine':cfg.model_dump()})
    assert response.json()['ok'] and response.json()['method']=='text_completion'
    assert generate.call_args.kwargs['model']=='gemini-3.8-flash'


def test_discovery_offers_flash_when_its_api_capabilities_are_supported(configured,monkeypatch):
    rows=[SimpleNamespace(name='models/gemini-flash-live',supported_actions=['bidiGenerateContent']),SimpleNamespace(name='models/gemini-3.8-flash',supported_actions=['generateContent'])]
    monkeypatch.setattr(app.genai,'Client',lambda **kw:SimpleNamespace(models=SimpleNamespace(list=lambda **kw:rows),close=Mock()))
    result=client.get('/api/engine/gemini-models',headers=ADMIN).json()
    assert 'gemini-flash-live' in result['models']
    assert 'gemini-3.8-flash' not in result['models']
    assert 'gemini-3.8-flash' in result['summary_models']


def test_controlled_fault_injection_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv('ENABLE_ENGINE_FAULT_INJECTION',raising=False)
    response=client.post(f'/api/calls/{ID}/engine-fault',headers=ADMIN,json={'category':'quota_exhausted'})
    assert response.status_code==403


def test_fault_injection_targets_only_selected_conversation(monkeypatch,database):
    monkeypatch.setenv('ENABLE_ENGINE_FAULT_INJECTION','1')
    cursor=Cursor();database(cursor)
    response=client.post(f'/api/calls/{ID}/engine-fault',headers=ADMIN,json={'category':'quota_exhausted'})
    assert response.status_code==202 and response.json()['controlled_test']
    assert cursor.queries[0][1]==('quota_exhausted',ID)
    assert "final_provider='gemini'" in cursor.queries[0][0]


def test_keypad_gate_cannot_be_enabled_without_verified_transport(monkeypatch):
    monkeypatch.delenv('AUDIOSOCKET_DTMF_VERIFIED',raising=False)
    response=client.put('/api/settings',headers=ADMIN,json={**app.DEFAULT,'engine':EngineSettings(require_pre_ai_consent=True).model_dump()})
    assert response.status_code==422 and 'DTMF' in response.json()['detail']
