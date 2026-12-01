import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None, demo_mode=True, database_path=str(tmp_path / "test.db"),
        audio_dir=str(tmp_path / "audio"), allowed_origins=["http://testserver"],
        frontend_url="http://testserver",
    )


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def account(client):
    response = client.post("/api/auth/register", json={
        "name": "Test Listener", "email": "listener@example.com", "password": "long-passphrase-123",
    })
    assert response.status_code == 201
    return response.json()


@pytest.fixture
def briefing(client, account):
    response = client.post("/api/briefings", json={
        "title": "Startup signal", "topic": "Startup funding announced in the last 24 hours",
        "daily_time": "08:00", "timezone": "America/Los_Angeles", "voice": "Kaveri",
    })
    assert response.status_code == 201
    return response.json()
