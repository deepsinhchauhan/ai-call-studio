from types import SimpleNamespace
from unittest.mock import Mock,AsyncMock
import uuid
import pytest
from fastapi.testclient import TestClient
import app
from conftest import Cursor

ID = '12345678-1234-4234-8234-123456789abc'
ADMIN = {'Authorization':'Bearer test-admin-only'}
ENGINE = {'Authorization':'Bearer test-engine-only'}
client = TestClient(app.app)


@pytest.mark.parametrize('method,path', [
    ('GET','/api/settings'),('PUT','/api/settings'),('GET','/api/calls'),
    ('POST','/api/calls'),('GET',f'/api/calls/{ID}'),('DELETE',f'/api/calls/{ID}'),
    ('POST',f'/api/calls/{ID}/summarize'),('POST',f'/api/calls/{ID}/hangup'),
    ('GET','/api/capabilities'),('GET','/api/gateway'),('POST','/internal/calls'),
    ('POST',f'/internal/calls/{ID}/events'),('POST',f'/internal/calls/{ID}/finish'),
    ('GET',f'/internal/calls/{ID}/control'),('POST','/internal/telephony')])
def test_protected_routes(method,path):
    assert client.request(method,path,json={} if method in {'POST','PUT'} else None).status_code == 401


def test_credentials_are_separate():
    assert client.get('/api/settings',headers=ENGINE).status_code == 401
    assert client.post('/internal/calls',headers=ADMIN,json={}).status_code == 401

def test_gateway_status_is_authenticated_and_excludes_connection_details(monkeypatch):
    monkeypatch.setattr(app.AMI,'gateway_status',lambda self:{'endpoint':'android-gw','state':'offline','connected':False,'in_call':False})
    result=client.get('/api/gateway',headers=ADMIN)
    assert result.status_code==200
    assert result.json()['connected'] is False and result.json()['checked_at']
    assert not {'host','username','password','contact'} & set(result.json())


def test_history_order(database):
    c=Cursor([{'id':ID}]); database(c)
    assert client.get('/api/calls',headers=ADMIN).json()==[{'id':ID}]
    assert 'ORDER BY started_at DESC, id DESC LIMIT 200' in c.queries[0][0]


def test_transcript_order_and_ingestion(database):
    c=Cursor(); database(c)
    response=client.post(f'/internal/calls/{ID}/events',headers=ENGINE,json={'events':[
        {'seq':2,'speaker':'caller','message':'Hello','elapsed_ms':1200}]})
    assert response.status_code==200
    assert 'INSERT IGNORE' in c.queries[0][0]
    assert c.queries[0][1]==[(ID,2,'caller','Hello',1200,None,None,'unknown')]
    c=Cursor([{'seq':1},{'seq':2}]);database(c)
    assert app.transcript(ID)==[{'seq':1},{'seq':2}]
    assert 'ORDER BY seq' in c.queries[0][0]


def test_metadata_full_number_and_name(database):
    c=Cursor();database(c)
    r=client.post('/internal/telephony',headers=ENGINE,json={
        'id':ID,'direction':'incoming','phone_raw':'<sip:+919876543210@pbx>',
        'contact_name':'Saved name','asterisk_channel':'PJSIP/android-gw-0001','telephony_uniqueid':'123.4'})
    assert r.status_code==200
    assert c.queries[1][1][:3]==('+919876543210','<sip:+919876543210@pbx>','Saved name')


def test_withheld_number_is_not_saved(database):
    c=Cursor();database(c)
    r=client.post('/internal/telephony',headers=ENGINE,json={'id':ID,'direction':'incoming',
        'phone_raw':'+919876543210','contact_name':'Private','withheld':True,
        'asterisk_channel':'PJSIP/a','telephony_uniqueid':'x'})
    assert r.status_code==200
    assert c.queries[1][1][:3]==(None,None,None)


def test_per_call_instructions_do_not_change_settings(database,monkeypatch):
    c=Cursor({'status':'dialing','objective':'Arrange a visit','instructions':'Ask for Tuesday',
        'language':'Gujarati','greeting':'Hello','collect_fields':'Time','expected_outcome':'Appointment'})
    database(c,Cursor())
    original={'system_instruction':'Global','greeting':'Default','language':'Automatic'}
    monkeypatch.setattr(app,'settings',lambda:original)
    result=app.start(app.Start(id=ID,direction='unknown',controls=True))
    assert 'Arrange a visit' in result['system_instruction']
    assert 'Ask for Tuesday' in result['system_instruction']
    assert result['language']=='Gujarati'
    assert original['system_instruction']=='Global'


def test_cancelled_session_cannot_start(database):
    database(Cursor({'status':'dialing','hangup_requested':1}))
    assert client.post('/internal/calls',headers=ENGINE,json={'id':ID,'direction':'unknown','controls':True}).status_code==409


def test_origination_disabled_without_configuration():
    assert client.post('/api/calls',headers=ADMIN,json={'phone_number':'9876543210','objective':'Hello'}).status_code==503


@pytest.mark.parametrize('number',['123','+12025550123','9876543210\r\nAction: Command','a'*10])
def test_invalid_or_unsupported_destination(number,monkeypatch):
    monkeypatch.setattr(app,'AMI',lambda:SimpleNamespace(configured=True))
    assert client.post('/api/calls',headers=ADMIN,json={'phone_number':number,'objective':'Hello'}).status_code==422


def test_outgoing_reservation_and_target(monkeypatch,database):
    ami=SimpleNamespace(configured=True,originate=Mock())
    monkeypatch.setattr(app,'AMI',lambda:ami)
    c=Cursor({'acquired':1},{'n':0},{'n':0});database(c)
    response=client.post('/api/calls',headers=ADMIN,json={'phone_number':'+91 98765 43210','objective':'Arrange delivery'})
    assert response.status_code==202
    call_id=response.json()['id'];uuid.UUID(call_id)
    ami.originate.assert_called_once_with(call_id,'9876543210')
    assert c.queries[-2][0]=='COMMIT'
    assert 'RELEASE_LOCK' in c.queries[-1][0]


@pytest.mark.parametrize('active,recent,expected',[(1,0,409),(0,1,429)])
def test_busy_and_rate_limit(monkeypatch,database,active,recent,expected):
    monkeypatch.setattr(app,'AMI',lambda:SimpleNamespace(configured=True))
    database(Cursor({'acquired':1},{'n':active},{'n':recent}))
    assert client.post('/api/calls',headers=ADMIN,json={'phone_number':'9876543210','objective':'Hello'}).status_code==expected


def test_origination_failure_is_recorded(monkeypatch,database):
    from telephony import TelephonyError
    monkeypatch.setattr(app,'AMI',lambda:SimpleNamespace(configured=True,originate=Mock(side_effect=TelephonyError())))
    failure=Cursor();database(Cursor({'acquired':1},{'n':0},{'n':0}),failure)
    assert client.post('/api/calls',headers=ADMIN,json={'phone_number':'9876543210','objective':'Hello'}).status_code==502
    assert 'originate_failed' in failure.queries[0][0]


def test_active_hangup_is_scoped(database):
    c=Cursor({'status':'active','control_ready':1});database(c)
    assert client.post(f'/api/calls/{ID}/hangup',headers=ADMIN).status_code==202
    assert c.queries[-1][1]==(ID,)


def test_legacy_bridge_does_not_advertise_hangup(database):
    database(Cursor({'status':'active','control_ready':0}))
    assert client.post(f'/api/calls/{ID}/hangup',headers=ADMIN).status_code==409


def test_summary_success_and_failure(monkeypatch,database):
    monkeypatch.setattr(app,'transcript',lambda _: [{'message':'hello'}])
    monkeypatch.setattr(app.genai,'Client',lambda **_:SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_:SimpleNamespace(text='Summary'))))
    monkeypatch.setattr(app,'gemini_live_summary',AsyncMock(return_value='Summary'))
    c=Cursor();database(Cursor({'engine_config':None,'active_calls':0}),c);app.summary_job(ID)
    assert c.queries[0][1]==('Summary','gemini','gemini-3.8-live',ID)
    monkeypatch.setattr(app.genai,'Client',Mock(side_effect=RuntimeError('provider unavailable')))
    c=Cursor();database(Cursor({'engine_config':None,'active_calls':0}),c);app.summary_job(ID)
    assert "summary_status='failed'" in c.queries[0][0]


def test_summary_database_read_failure_is_handled(monkeypatch,database):
    monkeypatch.setattr(app,'transcript',Mock(side_effect=RuntimeError('database read failed')))
    c=Cursor();database(Cursor({'engine_config':None,'active_calls':0}),c);app.summary_job(ID)
    assert "summary_status='failed'" in c.queries[0][0]


def test_finalization_preserves_reason_and_is_idempotent(monkeypatch,database):
    monkeypatch.setattr(app,'summary_job',Mock())
    c=Cursor(rowcount=0);database(c)
    r=client.post(f'/internal/calls/{ID}/finish',headers=ENGINE,json={'status':'ended','hangup_reason':'consent_refused','consent_status':'refused'})
    assert r.status_code==200
    assert c.queries[0][1]==('ended','consent_refused','refused',False,ID)
    app.summary_job.assert_not_called()


def test_stale_pending_attempts_have_a_bounded_lifetime(database):
    c=Cursor();database(c);app.expire_pending()
    assert "status IN ('dialing','connecting')" in c.queries[0][0]
    assert 'INTERVAL 90 SECOND' in c.queries[0][0]
    assert "status='active' AND engine_revision=0" in c.queries[0][0]


def test_socket_cannot_create_an_unregistered_call(database):
    c=Cursor(None);database(c)
    response=client.post('/internal/calls',headers=ENGINE,json={'id':ID,'direction':'unknown','controls':True})
    assert response.status_code==409
    assert len(c.queries)==1 and c.queries[0][0].startswith('SELECT')


@pytest.mark.parametrize('row',[{'status':'active','control_ready':0},
                              {'status':'active','control_ready':1},
                              {'status':'connecting','control_ready':1}])
def test_socket_registration_is_single_use(database,row):
    c=Cursor(row);database(c)
    assert client.post('/internal/calls',headers=ENGINE,json={'id':ID,'direction':'unknown','controls':True}).status_code==409
    assert not any(q.startswith(('INSERT','UPDATE')) for q,_ in c.queries)


@pytest.mark.parametrize('status',['connecting','dialing'])
def test_registered_socket_claim_is_locked_and_atomic(database,monkeypatch,status):
    c=Cursor({'status':status,'control_ready':0,'direction':'incoming'})
    database(c,Cursor())
    monkeypatch.setattr(app,'settings',lambda:{'system_instruction':'Test','greeting':'Hello','language':'Hindi'})
    result=client.post('/internal/calls',headers=ENGINE,json={'id':ID,'direction':'unknown','controls':True})
    assert result.status_code==200 and result.json()['call']['direction']=='incoming'
    assert c.queries[0][0].endswith('FOR UPDATE')
    assert c.queries[1][1]==(True,ID)
