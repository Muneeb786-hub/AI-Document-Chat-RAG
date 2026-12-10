import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from tests.conftest import AUTH_HEADERS
from app.core.config import settings


@pytest.mark.asyncio
async def test_health_check_endpoint():
    """Verify that the health check endpoint returns 200 OK and expected metadata."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=AUTH_HEADERS) as client:
        response = await client.get(f"{settings.API_V1_STR}/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == settings.PROJECT_NAME
        assert data["version"] == settings.VERSION


@pytest.mark.asyncio
async def test_readiness_check_endpoint():
    """Verify that the readiness check endpoint returns storage status."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=AUTH_HEADERS) as client:
        response = await client.get(f"{settings.API_V1_STR}/ready")
        data = response.json()
        assert response.status_code == (200 if data["status"] == "ready" else 503)
        assert "status" in data
        assert "storage" in data
        assert "model_config" in data
        assert data["storage"]["metadata_database_ready"] is True


@pytest.mark.asyncio
async def test_storage_outage_fails_readiness_but_not_liveness(monkeypatch):
    from app.api.v1.endpoints import health
    def unavailable():
        raise OSError('private storage diagnostic')
    monkeypatch.setattr(health.document_repository, 'ping', unavailable)
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        ready = await client.get('/api/v1/ready')
        live = await client.get('/api/v1/health')
    assert ready.status_code == 503
    assert ready.json()['storage']['metadata_database_ready'] is False
    assert 'private storage diagnostic' not in ready.text
    assert live.status_code == 200


@pytest.mark.asyncio
async def test_missing_upload_volume_fails_readiness(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'UPLOAD_DIRECTORY', str(tmp_path / 'missing-volume'))
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        response = await client.get('/api/v1/ready')
    assert response.status_code == 503
    assert response.json()['storage']['upload_directory_ready'] is False
