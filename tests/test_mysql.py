"""Opt-in real local database tests. Never use production credentials or data."""
import os
import uuid
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock
import pymysql
import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
import app
from migrate import migrate,COLUMNS

REAL_CONNECT=pymysql.connect
pytestmark=pytest.mark.skipif(os.getenv('CALL_STUDIO_TEST_MYSQL')!='1',reason='Set CALL_STUDIO_TEST_MYSQL=1 for isolated local MySQL tests')


@pytest.fixture
def mysql(monkeypatch):
    cfg=dotenv_values('.env.local')
    assert cfg['DB_PORT']=='13307' and cfg['DB_NAME']=='callstudio_local'
    name='callstudio_test_'+uuid.uuid4().hex
    admin=REAL_CONNECT(host='127.0.0.1',port=13307,user='root',password=cfg['LOCAL_MYSQL_ROOT_PASSWORD'],autocommit=True)
    with admin.cursor() as cursor:cursor.execute('CREATE DATABASE `'+name+'` CHARACTER SET utf8mb4')
    @contextmanager
    def db():
        connection=REAL_CONNECT(host='127.0.0.1',port=13307,user='root',password=cfg['LOCAL_MYSQL_ROOT_PASSWORD'],database=name,
            cursorclass=pymysql.cursors.DictCursor,init_command="SET time_zone = '+00:00'")
        try:
            with connection.cursor() as cursor:yield cursor
            connection.commit()
        except BaseException:connection.rollback();raise
        finally:connection.close()
    monkeypatch.setattr(app,'db',db)
    try:yield db
    finally:
        with admin.cursor() as cursor:cursor.execute('DROP DATABASE `'+name+'`')
        admin.close()


def test_real_database_socket_registration_is_required_and_single_use(mysql,monkeypatch):
    import json
    monkeypatch.setattr(app,'summary_job',Mock())
    engine={'Authorization':'Bearer test-engine-only'};admin={'Authorization':'Bearer test-admin-only'}
    call_id=str(uuid.uuid4())
    body={'id':call_id,'direction':'unknown','controls':True}
    with TestClient(app.app) as client:
        assert client.post('/internal/calls',headers=engine,json=body).status_code==409
        with mysql() as cursor:
            cursor.execute('SELECT COUNT(*) AS n FROM calls WHERE id=%s',(call_id,))
            assert cursor.fetchone()['n']==0
        assert client.post('/internal/telephony',headers=engine,json={
            'id':call_id,'direction':'incoming','phone_raw':None,
            'asterisk_channel':'PJSIP/dummy','telephony_uniqueid':'dummy-call'}).status_code==200
        assert client.post('/internal/calls',headers=engine,json=body).status_code==200
        assert client.post('/internal/calls',headers=engine,json=body).status_code==409
        metrics={'revision':1,'engine_mode':'auto','engine_config':app.EngineSettings().model_dump(),
                 'engine_status':'active','engine_metrics':{'latency':{'samples':'<span>marker</span>'}}}
        assert client.post(f'/internal/calls/{call_id}/engine',headers=engine,json=metrics).status_code==422
        metrics['engine_metrics']={'latency':{'samples':2,'mean':1,'p95':1}}
        assert client.post(f'/internal/calls/{call_id}/engine',headers=engine,json=metrics).status_code==200
        detail=client.get('/api/calls/'+call_id,headers=admin).json()
        stored=detail['engine_metrics']
        assert (json.loads(stored) if isinstance(stored,str) else stored)['latency']['samples']==2
        assert detail['status']=='active' and detail['control_ready']==1
        assert client.post(f'/internal/calls/{call_id}/finish',headers=engine,json={'status':'ended'}).status_code==200
        assert client.post('/internal/calls',headers=engine,json=body).status_code==409
        orphan,initializing=str(uuid.uuid4()),str(uuid.uuid4())
        with mysql() as cursor:
            for identifier,seconds in [(orphan,301),(initializing,100)]:
                cursor.execute("INSERT INTO calls(id,direction,status,started_at) VALUES(%s,'incoming','active',UTC_TIMESTAMP(6) - INTERVAL %s SECOND)",(identifier,seconds))
        app.expire_pending()
        with mysql() as cursor:
            cursor.execute('SELECT id,status FROM calls WHERE id IN (%s,%s)',(orphan,initializing))
            states={row['id']:row['status'] for row in cursor.fetchall()}
        assert states=={orphan:'error',initializing:'active'}


def test_real_database_call_lifecycle(mysql,monkeypatch):
    monkeypatch.setattr(app,'summary_job',Mock())
    monkeypatch.setattr(app,'AMI',lambda: type('Fake',(),{'configured':True,'originate':lambda *a:None})())
    with TestClient(app.app) as client:
        with mysql() as cursor:
            cursor.execute('SHOW INDEX FROM calls')
            assert {'idx_calls_started','idx_calls_phone','idx_calls_contact'}<={row['Key_name'] for row in cursor.fetchall()}
        admin={'Authorization':'Bearer test-admin-only'};engine={'Authorization':'Bearer test-engine-only'}
        response=client.post('/api/calls',headers=admin,json={'phone_number':'9876543210','objective':'Confirm delivery','instructions':'Ask time'})
        assert response.status_code==202
        call_id=response.json()['id']
        assert client.post('/internal/telephony',headers=engine,json={'id':call_id,'direction':'outgoing','phone_raw':None,
            'asterisk_channel':'Local/test;1','telephony_uniqueid':call_id}).status_code==200
        start=client.post('/internal/calls',headers=engine,json={'id':call_id,'direction':'unknown','controls':True})
        assert start.status_code==200 and 'Confirm delivery' in start.json()['system_instruction']
        body={'events':[{'seq':2,'speaker':'agent','message':'Hi','elapsed_ms':1000},{'seq':1,'speaker':'caller','message':'Hello','elapsed_ms':500}]}
        for _ in range(2):assert client.post('/internal/calls/'+call_id+'/events',headers=engine,json=body).status_code==200
        assert client.post('/api/calls/'+call_id+'/hangup',headers=admin).status_code==202
        assert client.get('/internal/calls/'+call_id+'/control',headers=engine).json()['hangup_requested']
        assert client.post('/internal/calls/'+call_id+'/finish',headers=engine,json={'status':'ended','hangup_reason':'dashboard_requested'}).status_code==200
        result=client.get('/api/calls/'+call_id,headers=admin).json()
        assert result['phone_number']=='+919876543210' and result['status']=='ended'
        assert [row['seq'] for row in result['transcript']]==[1,2]
        assert result['hangup_reason']=='dashboard_requested'


def test_real_migration_backs_up_preserves_history_and_is_repeatable(mysql,tmp_path):
    with mysql() as cursor:
        cursor.execute('CREATE TABLE calls(id CHAR(36) PRIMARY KEY,direction VARCHAR(12),status VARCHAR(24),started_at DATETIME(6),ended_at DATETIME(6),summary TEXT,summary_status VARCHAR(24))')
        cursor.execute('CREATE TABLE transcripts(call_id CHAR(36),seq INT,speaker VARCHAR(12),message TEXT,elapsed_ms INT,PRIMARY KEY(call_id,seq))')
        cursor.execute('CREATE TABLE settings(id INT PRIMARY KEY,config JSON)')
        cursor.execute("INSERT INTO calls(id,status,summary) VALUES('old','ended','Keep history')")
    with mysql() as cursor:
        path=migrate(cursor.connection,tmp_path)
        assert path.exists() and 'Keep history' in path.read_text()
        cursor.execute('SHOW COLUMNS FROM calls');assert set(COLUMNS)<={row['Field'] for row in cursor.fetchall()}
        cursor.execute('SELECT summary FROM calls WHERE id=%s',('old',));assert cursor.fetchone()['summary']=='Keep history'
        migrate(cursor.connection,tmp_path)


def test_real_template_persistence_snapshot_and_migration_backup(mysql,monkeypatch,tmp_path):
    monkeypatch.setattr(app,'summary_job',Mock())
    monkeypatch.setattr(app,'AMI',lambda: type('Fake',(),{'configured':True,'originate':lambda *a:None})())
    admin={'Authorization':'Bearer test-admin-only'};engine={'Authorization':'Bearer test-engine-only'}
    template={'name':'Interview availability','category':'HR','objective':'Interview for {{role}}',
              'instructions':'Ask availability.','collect_fields':'Preferred slot',
              'variables':[{'key':'role','label':'Role','default_value':'Designer'}]}
    with TestClient(app.app) as client:
        created=client.post('/api/templates',headers=admin,json=template)
        assert created.status_code==201
        saved=created.json();template_id=saved['id']
        assert client.get('/api/templates',headers=admin).json()[0]['id']==template_id
        call=client.post('/api/calls',headers=admin,json={'phone_number':'9876543210','template_id':template_id,
                        'template_revision':1,'template_variables':{}})
        assert call.status_code==202
        call_id=call.json()['id']
        assert client.put('/api/templates/'+template_id,headers=admin,
                          json={**template,'name':'Updated interview','objective':'Changed {{role}}','revision':1}).status_code==200
        assert client.delete('/api/templates/'+template_id,headers=admin).status_code==200
        assert client.get('/api/templates',headers=admin).json()==[]
        detail=client.get('/api/calls/'+call_id,headers=admin).json()
        assert detail['objective']=='Interview for Designer'
        assert detail['call_template_name']=='Interview availability'
        start=client.post('/internal/calls',headers=engine,json={'id':call_id,'direction':'outgoing','controls':True})
        assert start.status_code==200 and 'Interview for Designer' in start.json()['system_instruction']
        assert client.post('/internal/calls/'+call_id+'/finish',headers=engine,json={'status':'ended'}).status_code==200
        saved=client.post('/api/templates',headers=admin,json=template).json()
        with mysql() as cursor:
            path=migrate(cursor.connection,tmp_path)
            assert 'call_templates' in path.read_text() and 'Interview availability' in path.read_text()
            migrate(cursor.connection,tmp_path)
        assert client.get('/api/templates',headers=admin).json()[0]['id']==saved['id']
