"""Explicit, additive migration with a database backup before any DDL.

Run with the production backend venv only after approval: python -B backend/migrate.py --apply
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import os
import pymysql
from call_templates import TEMPLATE_SCHEMA
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
COLUMNS = {
    'call_template_id': 'CHAR(36) NULL', 'call_template_name': 'VARCHAR(120) NULL',
    'phone_number': 'VARCHAR(32) NULL', 'phone_raw': 'VARCHAR(128) NULL',
    'contact_name': 'VARCHAR(200) NULL', 'asterisk_channel': 'VARCHAR(256) NULL',
    'telephony_uniqueid': 'VARCHAR(128) NULL', 'objective': 'TEXT NULL',
    'instructions': 'TEXT NULL', 'language': 'VARCHAR(40) NULL', 'greeting': 'TEXT NULL',
    'collect_fields': 'TEXT NULL', 'expected_outcome': 'TEXT NULL',
    'hangup_reason': 'VARCHAR(80) NULL', 'consent_status': "VARCHAR(24) NOT NULL DEFAULT 'unknown'",
    'hangup_requested': 'BOOLEAN NOT NULL DEFAULT FALSE',
    'control_ready': 'BOOLEAN NOT NULL DEFAULT FALSE',
    'engine_mode': 'VARCHAR(24) NULL', 'engine_config': 'JSON NULL',
    'initial_provider': 'VARCHAR(80) NULL', 'final_provider': 'VARCHAR(80) NULL',
    'engine_status': "VARCHAR(24) NOT NULL DEFAULT 'unknown'",
    'engine_revision': 'INT NOT NULL DEFAULT 0', 'provider_switches': 'JSON NULL',
    'failover_reason': 'VARCHAR(80) NULL', 'engine_health': 'JSON NULL', 'engine_metrics': 'JSON NULL',
    'summary_provider': 'VARCHAR(80) NULL', 'summary_model': 'VARCHAR(200) NULL',
    'transcript_delivery_failed': 'BOOLEAN NOT NULL DEFAULT FALSE',
    'engine_fault': 'VARCHAR(80) NULL',
}
TRANSCRIPT_COLUMNS = {'provider': 'VARCHAR(80) NULL', 'turn_id': 'VARCHAR(80) NULL',
                      'delivery_status': "VARCHAR(24) NOT NULL DEFAULT 'unknown'"}


def connect():
    load_dotenv(ROOT / os.getenv('CALL_STUDIO_ENV_FILE','.env'))
    return pymysql.connect(host=os.getenv('DB_HOST', '127.0.0.1'), port=int(os.getenv('DB_PORT', '3307')),
                           user=os.getenv('DB_USER', 'callstudio_app'), password=os.environ['DB_PASSWORD'],
                           database=os.getenv('DB_NAME', 'callstudio'), charset='utf8mb4',
                           cursorclass=pymysql.cursors.DictCursor)


def connect_admin(socket_path):
    """Explicit Linux migration access; the runtime application account stays restricted."""
    if getattr(os, 'geteuid', lambda: -1)() != 0:
        raise RuntimeError('Local administrator migration requires root')
    load_dotenv(ROOT / os.getenv('CALL_STUDIO_ENV_FILE', '.env'))
    connection = pymysql.connect(unix_socket=socket_path, user='root',
                                 database=os.getenv('DB_NAME', 'callstudio'), charset='utf8mb4',
                                 cursorclass=pymysql.cursors.DictCursor)
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT @@port AS port')
            if int(cursor.fetchone()['port']) != int(os.getenv('DB_PORT', '3307')):
                raise RuntimeError('Administrator socket belongs to a different MySQL instance')
    except BaseException:
        connection.close()
        raise
    return connection


def migrate(connection, backup_dir):
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = backup_dir / ('callstudio-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.jsonl')
    with connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS n FROM calls WHERE status IN ('active','dialing','connecting')")
        if cursor.fetchone()['n']:
            raise RuntimeError('A call is active; migration refused')
        # This backup contains private history; it stays outside Git and the release.
        with open(path, 'x', encoding='utf-8',
                  opener=lambda name, flags: os.open(name, flags, 0o600)) as out:
            try:
                cursor.execute("SHOW TABLES LIKE 'call_templates'")
                template_tables=('call_templates',) if cursor.fetchone() else ()
                for table in ('calls', 'transcripts', 'settings')+template_tables:
                    cursor.execute('SHOW CREATE TABLE `' + table + '`')
                    out.write(json.dumps({'table': table, 'schema': cursor.fetchone()}, default=str) + '\n')
                    with connection.cursor(pymysql.cursors.SSDictCursor) as records:
                        records.execute('SELECT * FROM `' + table + '`')
                        while rows := records.fetchmany(200):
                            for row in rows:
                                out.write(json.dumps({'table': table, 'row': row}, default=str, ensure_ascii=False) + '\n')
            except BaseException:
                raise RuntimeError('Backup failed; schema has not been changed') from None
        cursor.execute(TEMPLATE_SCHEMA)
        cursor.execute('SHOW COLUMNS FROM calls')
        existing = {row['Field'] for row in cursor.fetchall()}
        for name, definition in COLUMNS.items():
            if name not in existing:
                cursor.execute(f'ALTER TABLE calls ADD COLUMN `{name}` {definition}')
        cursor.execute('SHOW COLUMNS FROM transcripts')
        transcript_columns = {row['Field'] for row in cursor.fetchall()}
        for name, definition in TRANSCRIPT_COLUMNS.items():
            if name not in transcript_columns:
                cursor.execute(f'ALTER TABLE transcripts ADD COLUMN `{name}` {definition}')
        cursor.execute('SHOW INDEX FROM calls')
        indexes = {row['Key_name'] for row in cursor.fetchall()}
        for name, fields in {'idx_calls_started': 'started_at, id',
                             'idx_calls_phone': 'phone_number', 'idx_calls_contact': 'contact_name'}.items():
            if name not in indexes:
                cursor.execute(f'CREATE INDEX `{name}` ON calls ({fields})')
    connection.commit()
    return path


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--admin-socket', help='Existing local root-authenticated MySQL socket (root only)')
    parser.add_argument('--backup-dir', default=str(ROOT.parent / 'call-studio-backups' / 'database'))
    args = parser.parse_args()
    if not args.apply:
        parser.exit(message='No changes made. Review this migration, then use --apply.\n')
    db_connection = connect_admin(args.admin_socket) if args.admin_socket else connect()
    try:
        print('Migration complete. Private database backup:', migrate(db_connection, args.backup_dir))
    finally:
        db_connection.close()
