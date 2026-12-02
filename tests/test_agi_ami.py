import importlib.util
import io
from unittest.mock import Mock
import pytest
from telephony import AMI

spec=importlib.util.spec_from_file_location('metadata_agi','asterisk/metadata_agi.py')
agi_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(agi_module)
ID='12345678-1234-4234-8234-123456789abc'

@pytest.mark.parametrize('device_state,connected,in_call',[
    ('NOT_INUSE',True,False),('INUSE',True,True),('BUSY',True,True),
    ('RINGING',True,True),('ONHOLD',True,True),('UNAVAILABLE',False,False),
    ('INVALID',None,False),('UNKNOWN',None,False),('',None,False),
])
def test_gateway_status_only_reads_the_fixed_endpoint(monkeypatch,device_state,connected,in_call):
    monkeypatch.setenv('AMI_USERNAME','test');monkeypatch.setenv('AMI_PASSWORD','test')
    ami=AMI();exchange=Mock(return_value={'Value':device_state})
    monkeypatch.setattr(ami,'_exchange',exchange)
    result=ami.gateway_status()
    assert result['connected'] is connected and result['in_call'] is in_call
    assert dict(exchange.call_args.args[0])=={'Action':'Getvar','Variable':'DEVICE_STATE(PJSIP/android-gw)'}

def test_gateway_monitor_failure_is_unknown_not_offline(monkeypatch):
    from telephony import TelephonyError
    monkeypatch.setenv('AMI_USERNAME','test');monkeypatch.setenv('AMI_PASSWORD','test')
    ami=AMI();monkeypatch.setattr(ami,'_exchange',Mock(side_effect=TelephonyError('unavailable')))
    assert ami.gateway_status()['connected'] is None

def test_unconfigured_gateway_does_not_contact_asterisk():
    assert AMI().gateway_status()['state']=='not_configured'


def test_agi_extracts_pai_and_correlates(monkeypatch):
    calls=[]
    class Fake:
        env={'agi_channel':'PJSIP/android-gw-001','agi_uniqueid':'123.4','agi_callerid':'android-gw','agi_calleridname':'Saved name'}
        def get(self,name):return {'STUDIO_SESSION':ID,'CALLERID(num-pres)':'allowed_not_screened',
            'PJSIP_HEADER(read,P-Asserted-Identity)':'<sip:+919876543210@pbx>'}.get(name)
        def set(self,*args):pass
    monkeypatch.setattr(agi_module,'post',lambda *args:calls.append(args))
    agi_module.run(Fake(),'incoming','start','test-token')
    body=calls[0][1]
    assert body['id']==ID and body['phone_raw']=='+919876543210'
    assert body['contact_name']=='Saved name' and not body['withheld']


def test_agi_protocol_is_separate_from_logs():
    source=io.StringIO('agi_channel: PJSIP/test\n\n200 result=1 (hello)\n')
    target=io.StringIO();agi=agi_module.AGI(source,target)
    assert agi.get('STUDIO_SESSION')=='hello'
    assert target.getvalue()=='GET FULL VARIABLE ${STUDIO_SESSION}\n'


def test_originate_only_uses_restricted_context_and_numeric_destination(monkeypatch):
    ami=AMI();exchange=Mock();monkeypatch.setattr(ami,'_exchange',exchange)
    ami.originate(ID,'9876543210')
    fields=dict(exchange.call_args.args[0])
    assert fields['Channel']=='Local/9876543210@vsa-ai-dial/n'
    assert fields['Context']=='vsa-ai-session' and fields['ChannelId']==ID
    assert fields['Variable']=='__STUDIO_SESSION='+ID
    with pytest.raises(ValueError):ami.originate(ID,'123\r\nAction: Command')


def test_hangup_never_targets_other_calls(monkeypatch):
    ami=AMI();exchange=Mock(side_effect=[[
        {'Uniqueid':'other','Channel':'PJSIP/unrelated'},
        {'Uniqueid':ID,'Channel':'Local/ours-001;1'}],{}])
    monkeypatch.setattr(ami,'_exchange',exchange)
    assert ami.hangup_dialing(ID)
    assert dict(exchange.call_args.args[0])['Channel']=='Local/ours-001;1'


def test_no_matching_channel_does_not_send_hangup(monkeypatch):
    ami=AMI();exchange=Mock(return_value=[{'Uniqueid':'other','Channel':'PJSIP/unrelated'}])
    monkeypatch.setattr(ami,'_exchange',exchange)
    assert not ami.hangup_dialing(ID)
    exchange.assert_called_once()


def test_ami_crlf_is_rejected():
    with pytest.raises(ValueError):AMI._send(io.BytesIO(),[('Channel','PJSIP/a\r\nAction: Command')])


@pytest.mark.parametrize('status_events',[False,True])
def test_ami_wire_protocol_and_action_ids(monkeypatch,status_events):
    import telephony
    monkeypatch.setenv('AMI_USERNAME','local-test');monkeypatch.setenv('AMI_PASSWORD','local-test-secret')
    monkeypatch.setattr(telephony.uuid,'uuid4',lambda:ID)
    response='Asterisk Call Manager/7.0\r\nResponse: Success\r\n\r\n'
    response+='Response: Success\r\nActionID: '+ID+'\r\n\r\n'
    if status_events:
        response+='Event: Status\r\nActionID: '+ID+'\r\nChannel: Local/ours\r\nUniqueid: '+ID+'\r\n\r\n'
        response+='Event: StatusComplete\r\nActionID: '+ID+'\r\n\r\n'
    class Stream:
        def __init__(self):self.input=io.BytesIO(response.encode());self.output=io.BytesIO()
        def readline(self,*a):return self.input.readline(*a)
        def write(self,data):self.output.write(data)
        def flush(self):pass
        def __enter__(self):return self
        def __exit__(self,*a):pass
    stream=Stream()
    class Connection:
        def settimeout(self,*a):pass
        def makefile(self,*a):return stream
        def __enter__(self):return self
        def __exit__(self,*a):pass
    monkeypatch.setattr(telephony.socket,'create_connection',lambda *a,**k:Connection())
    result=AMI()._exchange([('Action','Status' if status_events else 'Originate')],collect_status=status_events)
    if status_events:assert result[0]['Uniqueid']==ID
    else:assert result['Response']=='Success'
    assert b'Events: off\r\n' in stream.output.getvalue()


def test_ami_disconnect_and_network_failure(monkeypatch):
    from telephony import TelephonyError
    import telephony
    with pytest.raises(TelephonyError):AMI._read(io.BytesIO(b''))
    monkeypatch.setenv('AMI_USERNAME','test');monkeypatch.setenv('AMI_PASSWORD','test')
    monkeypatch.setattr(telephony.socket,'create_connection',Mock(side_effect=OSError()))
    with pytest.raises(TelephonyError,match='unavailable'):AMI()._exchange([('Action','Status')])
