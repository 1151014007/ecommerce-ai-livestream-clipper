from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from dotenv import dotenv_values
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.config import ROOT, Settings, get_settings
from app.core.db import Base, Database, assert_test_database
from app.core.security import hash_password
from app.models import User


@pytest.fixture(autouse=True)
def no_paid_network(monkeypatch):
    original = httpx.AsyncClient._send_single_request

    async def guarded(client, request):
        transport = client._transport_for_url(request.url)
        if isinstance(transport, httpx.AsyncHTTPTransport) and request.url.host not in {'127.0.0.1', 'localhost', '::1'}:
            raise RuntimeError('External paid HTTP is disabled in automated tests')
        return await original(client, request)

    monkeypatch.setattr(httpx.AsyncClient, '_send_single_request', guarded)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def db():
    url = dotenv_values(ROOT / '.env').get('TEST_DATABASE_URL', '')
    assert_test_database(url)
    schema = 'test_' + uuid4().hex
    database = Database(url, schema)
    async with database.engine.begin() as c:
        await c.execute(CreateSchema(schema))
        await c.run_sync(Base.metadata.create_all)
    yield database
    async with database.engine.begin() as c:
        await c.execute(DropSchema(schema, cascade=True))
    await database.close()


@pytest.fixture
def settings(db, tmp_path):
    private = dotenv_values(ROOT / '.env')
    kwargs = {k: private[k] for k in ['FFMPEG_BIN', 'FFPROBE_BIN', 'CHINESE_FONT_PATH'] if private.get(k)}
    return Settings(_env_file=None, DATABASE_URL=private['TEST_DATABASE_URL'],
                    SESSION_SECRET='isolated-test-session-secret-at-least32', MEDIA_ROOT=tmp_path / 'media', **kwargs)


@pytest_asyncio.fixture
async def user(db):
    row = User(username='operator', password_hash=hash_password('isolated-test-pass'))
    async with db.session() as s:
        s.add(row)
        await s.flush()
    return row


@pytest_asyncio.fixture
async def client(db, settings, user):
    from app.main import create_app
    app = create_app(settings, db)
    async with LifespanManager(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as c:
            yield c


@pytest_asyncio.fixture
async def authorized(client):
    await client.post('/api/v1/auth/login', json={'username': 'operator', 'password': 'isolated-test-pass'})
    client.headers['X-CSRF-Token'] = client.cookies['clipper_csrf']
    return client
