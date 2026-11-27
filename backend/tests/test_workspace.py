from httpx import ASGITransport, AsyncClient


async def test_safe_settings_are_private_and_do_not_expose_secrets(db, authorized, settings):
    from app.main import create_app
    app = create_app(settings, db)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anonymous:
        denied = await anonymous.get("/api/v1/settings")
        assert denied.status_code == 401
    response = await authorized.get("/api/v1/settings")
    assert response.status_code == 200
    data = response.json()
    assert data["cloud_enabled"] is False
    assert data["registration_enabled"] is False
    assert "text_model" in data and "asr_model" in data
    assert not any("key" in key or "secret" in key or "password" in key for key in data)
