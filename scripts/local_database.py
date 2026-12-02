"""Run an isolated Windows MySQL instance using the installed server binary.

Never reads/modifies the existing Windows service or its data directory.
"""
import argparse
import os
from pathlib import Path
import secrets
import socket
import subprocess
import time
import pymysql
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/'.artifacts/mysql'
ENV=ROOT/'.env.local'
PORT=13307


def initialize_env():
    if not ENV.exists():
        ENV.write_text('\n'.join([
            'DB_HOST=127.0.0.1',f'DB_PORT={PORT}','DB_NAME=callstudio_local','DB_USER=callstudio_app',
            'DB_PASSWORD='+secrets.token_hex(24),'LOCAL_MYSQL_ROOT_PASSWORD='+secrets.token_hex(24),
            'ADMIN_PASSWORD='+secrets.token_urlsafe(24),'ENGINE_TOKEN='+secrets.token_hex(32),
            'GEMINI_API_KEY=','SUMMARY_MODEL=gemini-3.8-flash','AMI_USERNAME=','AMI_PASSWORD=',
            'SILENCE_WARNING_SECONDS=0','SILENCE_HANGUP_SECONDS=0','']) ,encoding='utf-8')
    cfg=dotenv_values(ENV)
    if cfg.get('DB_NAME')!='callstudio_local' or cfg.get('DB_PORT')!=str(PORT):
        raise RuntimeError('Refusing a local environment that targets another database')
    return cfg


def start():
    cfg=initialize_env()
    servers=list(Path(os.environ.get('ProgramFiles','C:/Program Files')).glob('MySQL/MySQL Server*/bin/mysqld.exe'))
    if not servers:raise RuntimeError('Install MySQL Server 8.x first; no server binary found')
    server=servers[0]; DATA.parent.mkdir(parents=True,exist_ok=True)
    initialized=(DATA/'mysql').exists()
    marker=DATA.parent/'mysql-provisioned'
    provisioned=marker.exists()
    bootstrap=DATA.parent/'mysql-bootstrap.sql'
    if not initialized:
        DATA.mkdir(exist_ok=True)
        subprocess.run([str(server),'--no-defaults','--initialize-insecure','--datadir='+str(DATA)],check=True)
    # Check our dedicated port before launching. Never terminate an existing process.
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1',PORT))!=0:
            extra=[]
            if not provisioned:
                escaped=pymysql.converters.escape_string(cfg['LOCAL_MYSQL_ROOT_PASSWORD'])
                bootstrap.write_text("CREATE USER IF NOT EXISTS 'root'@'127.0.0.1' IDENTIFIED BY '"+escaped+"';\nGRANT ALL PRIVILEGES ON *.* TO 'root'@'127.0.0.1' WITH GRANT OPTION;\nALTER USER 'root'@'localhost' IDENTIFIED BY '"+escaped+"';\n",encoding='utf-8')
                bootstrap.chmod(0o600)
                extra=['--init-file='+str(bootstrap)]
            with (DATA.parent/'mysql-console.log').open('ab') as log:
                subprocess.Popen([str(server),'--no-defaults','--datadir='+str(DATA),
                    '--bind-address=127.0.0.1',f'--port={PORT}','--mysqlx=OFF','--skip-name-resolve',
                    '--console']+extra,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    for attempt in range(240):
        try:
            connection=pymysql.connect(host='127.0.0.1',port=PORT,user='root',
                password=cfg['LOCAL_MYSQL_ROOT_PASSWORD'],connect_timeout=2)
            break
        except pymysql.Error:
            if attempt==239:raise RuntimeError('Local MySQL did not become ready; see .artifacts/mysql-console.log') from None
            time.sleep(.25)
    with connection:
        with connection.cursor() as cursor:
            cursor.execute('SELECT @@datadir')
            if Path(cursor.fetchone()[0]).resolve()!=DATA.resolve():
                raise RuntimeError('Port 13307 belongs to another MySQL instance; no changes made')
            cursor.execute('CREATE DATABASE IF NOT EXISTS callstudio_local CHARACTER SET utf8mb4')
            cursor.execute("CREATE USER IF NOT EXISTS 'callstudio_app'@'127.0.0.1' IDENTIFIED BY %s",(cfg['DB_PASSWORD'],))
            cursor.execute("GRANT ALL PRIVILEGES ON callstudio_local.* TO 'callstudio_app'@'127.0.0.1'")
            if not provisioned:
                cursor.execute("ALTER USER 'root'@'localhost' IDENTIFIED BY %s",(cfg['LOCAL_MYSQL_ROOT_PASSWORD'],))
        connection.commit()
    marker.write_text('provisioned\n')
    bootstrap.unlink(missing_ok=True)
    print('Local MySQL ready at 127.0.0.1:13307 (callstudio_local).')


def stop():
    cfg=initialize_env()
    connection=pymysql.connect(host='127.0.0.1',port=PORT,user='root',password=cfg['LOCAL_MYSQL_ROOT_PASSWORD'])
    try:
        with connection.cursor() as cursor:cursor.execute('SHUTDOWN')
    finally:connection.close()
    print('Stopped the isolated local MySQL instance.')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['start','stop']);args=parser.parse_args()
    start() if args.action=='start' else stop()
