from fastapi.testclient import TestClient


def test_admin_config_requires_authentication():
    from main import app

    assert TestClient(app).get("/api/admin/config").status_code == 401


def test_admin_can_read_config(client):
    response = client.get("/api/admin/config")

    assert response.status_code == 200
    assert "max_concurrent_jobs" in response.json()
