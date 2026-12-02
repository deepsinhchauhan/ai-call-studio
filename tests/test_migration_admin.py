from contextlib import contextmanager
from types import SimpleNamespace
import pytest
import migrate


def test_admin_connection_requires_os_root(monkeypatch):
    monkeypatch.setattr(migrate.os,'geteuid',lambda:1000,raising=False)
    with pytest.raises(RuntimeError,match='requires root'):
        migrate.connect_admin('/run/mysql.sock')


@pytest.mark.parametrize('actual_port',[3307,3306])
def test_admin_socket_checks_instance_and_uses_no_app_password(monkeypatch,actual_port):
    monkeypatch.setattr(migrate.os,'geteuid',lambda:0,raising=False)
    monkeypatch.setenv('DB_PORT','3307')
    monkeypatch.setenv('DB_NAME','callstudio')
    calls=[];closed=[]
    cursor=SimpleNamespace(execute=lambda sql:calls.append(sql),fetchone=lambda:{'port':actual_port})
    @contextmanager
    def cursor_context():yield cursor
    connection=SimpleNamespace(cursor=cursor_context,close=lambda:closed.append(True))
    def connect(**kwargs):calls.append(kwargs);return connection
    monkeypatch.setattr(migrate.pymysql,'connect',connect)
    if actual_port==3307:
        assert migrate.connect_admin('/run/mysql.sock') is connection
        assert not closed
    else:
        with pytest.raises(RuntimeError,match='different MySQL instance'):
            migrate.connect_admin('/run/mysql.sock')
        assert closed==[True]
    assert calls[0]['unix_socket']=='/run/mysql.sock'
    assert calls[0]['user']=='root'
    assert calls[0]['database']=='callstudio'
    assert 'password' not in calls[0]
