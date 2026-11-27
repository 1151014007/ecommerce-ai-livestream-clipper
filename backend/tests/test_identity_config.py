import importlib.util

import pytest


def test_configuration_exists_without_provider_credentials():
    assert importlib.util.find_spec('app.core.config') is not None
    from app.core.config import Settings
    cfg = Settings(_env_file=None)
    assert not cfg.cloud_enabled and not cfg.cloud_bulk_enabled
    assert cfg.cloud_daily_limit_credits == 0
    assert cfg.cloud_max_reserved_credits_per_run == 0


def test_private_validation_never_echoes_key():
    from app.core.config import Settings
    secret = 'private-key-must-not-appear'
    with pytest.raises(ValueError) as err:
        Settings(_env_file=None, dashscope_api_key=secret, dashscope_base_url='https://wrong.example/v1')
    assert secret not in str(err.value)


@pytest.mark.parametrize('url', ['', 'postgresql+asyncpg://u:p@localhost/business', 'sqlite:///test_test'])
def test_tests_refuse_implicit_or_business_database(url):
    from app.core.db import assert_test_database
    with pytest.raises(ValueError):
        assert_test_database(url)


async def test_login_csrf_logout_and_private_boundary(client):
    assert (await client.get('/api/v1/auth/me')).status_code == 401


    bad = await client.post('/api/v1/auth/login', json={'username': 'operator', 'password': 'wrong'})
    assert bad.status_code == 401
    good = await client.post('/api/v1/auth/login', json={'username': 'operator', 'password': 'isolated-test-pass'})
    assert good.status_code == 200
    assert 'clipper_session' in client.cookies and 'clipper_csrf' in client.cookies
    assert (await client.post('/api/v1/auth/logout')).status_code == 403
    token = client.cookies['clipper_csrf']
    assert (await client.post('/api/v1/auth/logout', headers={'X-CSRF-Token': token})).status_code == 204
    assert (await client.get('/api/v1/auth/me')).status_code == 401


def test_local_configuration_preserves_existing_bytes(tmp_path):
    from scripts.configure_local import configure
    path = tmp_path / '.env'
    assert configure(path) is True
    original = path.read_bytes()
    assert configure(path) is False
    assert path.read_bytes() == original
    from dotenv import dotenv_values
    values = dotenv_values(path)
    assert len(values['SESSION_SECRET']) >= 32
    assert len(values['BOOTSTRAP_ADMIN_PASSWORD']) >= 12
