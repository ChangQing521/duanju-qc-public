from fastapi.testclient import TestClient


def test_subtitle_character_check_requires_authentication():
    from main import app

    response = TestClient(app).post("/api/qc/check-subtitle-chars", json={"srt_text": "x"})

    assert response.status_code == 401


def test_subtitle_character_check_rejects_empty_srt(client):
    response = client.post("/api/qc/check-subtitle-chars", json={"srt_text": ""})

    assert response.status_code == 400
