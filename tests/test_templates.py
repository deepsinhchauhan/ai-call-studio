import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient
import app
from call_templates import CallTemplate, resolve
from conftest import Cursor

ID='abcdefab-1234-4234-8234-123456789abc'
ADMIN={'Authorization':'Bearer test-admin-only'}
client=TestClient(app.app)


def sample(**extra):
    return {'name':'Interview availability','category':'HR','objective':'Interview for {{role}}',
            'instructions':'Ask about {{date}}. Confirm {{role}}.', 'collect_fields':'Availability on {{date}}',
            'expected_outcome':'Confirmed slot','greeting':'','language':'English',
            'variables':[{'key':'role','label':'Role','default_value':'Designer'},
                         {'key':'date','label':'Interview date','default_value':'Friday'}],**extra}


def record(**extra):
    return {'id':ID,'config':json.dumps(sample()),'revision':1,**extra}


@pytest.mark.parametrize('method,path',[('GET','/api/templates'),('POST','/api/templates'),
    ('PUT',f'/api/templates/{ID}'),('DELETE',f'/api/templates/{ID}')])
def test_templates_require_dashboard_auth(method,path):
    assert client.request(method,path,json={} if method in ('POST','PUT') else None).status_code==401
    assert client.request(method,path,headers={'Authorization':'Bearer test-engine-only'},json={} if method in ('POST','PUT') else None).status_code==401


def test_resolves_defaults_and_literal_values_without_changing_template():
    template=CallTemplate(**sample())
    result=resolve(template,{'role':'Research & Design <lead>','date':'Tuesday'})
    assert result['objective']=='Interview for Research & Design <lead>'
    assert result['instructions']=='Ask about Tuesday. Confirm Research & Design <lead>.'
    assert resolve(template,{})['collect_fields']=='Availability on Friday'
    assert template.variables[0].default_value=='Designer'


@pytest.mark.parametrize('changes',[
    {'name':' '},{'objective':' '},{'instructions':'Bad {{MISSING}}'},
    {'instructions':'Broken {{ role'},{'instructions':'{{role.__class__}}'},
    {'variables':[]},{'variables':[{'key':'role','label':'Role'}, {'key':'role','label':'Role'}]},
    {'variables':[{'key':'role','label':'Role'}, {'key':'date','label':'Date'}, {'key':'unused','label':'Unused'}]},
])
def test_invalid_templates_are_rejected(changes):
    with pytest.raises(ValidationError):CallTemplate(**sample(**changes))


@pytest.mark.parametrize('values',[{'date':''},{'wrong':'Tuesday'},{'role':'{{date}}'},{'role':'a'*1001}])
def test_missing_unknown_recursive_and_oversized_values_fail(values):
    with pytest.raises(ValueError):resolve(CallTemplate(**sample()),values)


def test_expansion_enforces_per_call_limits():
    template=CallTemplate(**sample(objective='{{role}} '*100))
    with pytest.raises(ValueError,match='too long'):resolve(template,{'role':'a'*30})


def test_crud_and_stale_edit_conflict(database):
    database(Cursor([record()]))
    assert client.get('/api/templates',headers=ADMIN).json()[0]['name']=='Interview availability'
    created=Cursor(record());database(created)
    assert client.post('/api/templates',headers=ADMIN,json=sample()).status_code==201
    assert 'INSERT INTO call_templates' in created.queries[0][0]
    changed=Cursor({'revision':1},record(revision=2));database(changed)
    assert client.put('/api/templates/'+ID,headers=ADMIN,json={**sample(),'revision':1}).json()['revision']==2
    assert 'revision=revision+1' in changed.queries[1][0]
    stale=Cursor({'revision':2});database(stale)
    assert client.put('/api/templates/'+ID,headers=ADMIN,json={**sample(),'revision':1}).status_code==409
    assert len(stale.queries)==1
    deleted=Cursor();database(deleted)
    assert client.delete('/api/templates/'+ID,headers=ADMIN).status_code==200
    assert all('calls ' not in sql for sql,_ in deleted.queries)


def test_missing_update_and_delete_are_404(database):
    database(Cursor(None));assert client.put('/api/templates/'+ID,headers=ADMIN,json={**sample(),'revision':1}).status_code==404
    database(Cursor(rowcount=0));assert client.delete('/api/templates/'+ID,headers=ADMIN).status_code==404


def test_template_call_snapshots_resolved_instructions_and_source(monkeypatch,database):
    ami=SimpleNamespace(configured=True,originate=Mock())
    monkeypatch.setattr(app,'AMI',lambda:ami)
    reservation=Cursor({'acquired':1},{'n':0},{'n':0})
    database(Cursor(record()),reservation)
    response=client.post('/api/calls',headers=ADMIN,json={'phone_number':'9876543210',
        'template_id':ID,'template_revision':1,'template_variables':{'date':'Monday'},
        'objective':'Client override must be ignored'})
    assert response.status_code==202
    sql,args=next((sql,args) for sql,args in reservation.queries if sql.startswith('INSERT'))
    assert args[4]=='Interview for Designer'
    assert args[5]=='Ask about Monday. Confirm Designer.'
    assert args[8]=='Availability on Monday'
    assert args[-2:]==(ID,'Interview availability')
    ami.originate.assert_called_once()


@pytest.mark.parametrize('template,variables,revision,status',[
    (None,{},1,404),(record(),{'date':''},1,422),
    (record(),{'unexpected':'x'},1,422),(record(revision=2),{},1,409)])
def test_invalid_template_call_never_reserves_or_dials(monkeypatch,database,template,variables,revision,status):
    ami=SimpleNamespace(configured=True,originate=Mock());monkeypatch.setattr(app,'AMI',lambda:ami)
    cursor=Cursor(template);database(cursor)
    response=client.post('/api/calls',headers=ADMIN,json={'phone_number':'9876543210',
        'template_id':ID,'template_revision':revision,'template_variables':variables})
    assert response.status_code==status
    assert len(cursor.queries)==1
    ami.originate.assert_not_called()
