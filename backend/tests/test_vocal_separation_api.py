from fastapi.testclient import TestClient


def test_vocal_separation_models_require_authentication():
    from main import app

    response = TestClient(app).get("/api/separate-vocals/models")

    assert response.status_code == 401


def test_vocal_separation_rejects_invalid_mode_before_upload_work(client):
    response = client.post(
        "/api/separate-vocals",
        data={"mode": "invalid", "model": "htdemucs"},
        files={"video": ("sample.mp4", b"not-a-video", "video/mp4")},
    )

    assert response.status_code == 400


def test_vocal_separation_download_rejects_unknown_job(client):
    response = client.get("/api/separate-vocals/download/missing/vocals")

    assert response.status_code == 404
