import os
from contextlib import contextmanager
from collections import deque
from types import SimpleNamespace
import pytest

# Test-only values. Never read the downloaded .env or contact MySQL/Google/Asterisk.
os.environ.update(DB_PASSWORD='test-db-only', ADMIN_PASSWORD='test-admin-only',
                  ENGINE_TOKEN='test-engine-only', GEMINI_API_KEY='test-gemini-only',
                  CALL_STUDIO_ENV_FILE='.env.test-does-not-exist', AMI_USERNAME='', AMI_PASSWORD='')
import app


class Cursor:
    def __init__(self, *rows, rowcount=1):
        self.rows = deque(rows)
        self.rowcount = rowcount
        self.queries = []
        self.connection = SimpleNamespace(commit=lambda: self.queries.append(('COMMIT', None)))

    def execute(self, sql, args=None):
        self.queries.append((sql, args))

    def executemany(self, sql, args):
        self.queries.append((sql, args))

    def fetchone(self):
        return self.rows.popleft()

    def fetchall(self):
        return self.rows.popleft()


@pytest.fixture(autouse=True)
def no_external_services(monkeypatch):
    def denied(*a, **kw):
        raise AssertionError('Automated tests must not contact external services')
    monkeypatch.setattr(app.pymysql, 'connect', denied)
    monkeypatch.setattr(app.genai, 'Client', denied)


@pytest.fixture
def database(monkeypatch):
    def install(*cursors):
        queue = deque(cursors)
        @contextmanager
        def db():
            cursor = queue.popleft()
            if isinstance(cursor, Exception):
                raise cursor
            yield cursor
        monkeypatch.setattr(app, 'db', db)
        return cursors
    return install
