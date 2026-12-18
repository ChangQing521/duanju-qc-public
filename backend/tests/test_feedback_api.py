from fastapi.testclient import TestClient


def test_feedback_submission_requires_authentication():
    from main import app

    response = TestClient(app).post("/api/feedback", json={"message": "help needed"})

    assert response.status_code == 401


def test_feedback_submission_rejects_empty_message(client, tmp_path, monkeypatch):
    import main

    monkeypatch.setattr(main, "_feedback_path", tmp_path / "feedback.json")

    response = client.post("/api/feedback", json={"message": "   "})

    assert response.status_code == 400


def test_admin_can_list_and_resolve_feedback(client, tmp_path, monkeypatch):
    import main

    monkeypatch.setattr(main, "_feedback_path", tmp_path / "feedback.json")

    submitted = client.post(
        "/api/feedback",
        json={"name": "tester", "contact": "test@example.com", "message": "timeline offset"},
        headers={"user-agent": "Feedback API test"},
    )
    assert submitted.status_code == 200
    assert submitted.json() == {"ok": True}

    listed = client.get("/api/feedback")
    assert listed.status_code == 200
    feedbacks = listed.json()["feedbacks"]
    assert len(feedbacks) == 1
    assert feedbacks[0]["id"] == 1
    assert feedbacks[0]["message"] == "timeline offset"
    assert feedbacks[0]["resolved"] is False

    resolved = client.post("/api/feedback/1/resolve")
    assert resolved.status_code == 200
    assert resolved.json() == {"ok": True}
    assert client.get("/api/feedback").json()["feedbacks"][0]["resolved"] is True


def test_resolving_missing_feedback_returns_not_found(client, tmp_path, monkeypatch):
    import main

    monkeypatch.setattr(main, "_feedback_path", tmp_path / "feedback.json")

    response = client.post("/api/feedback/999/resolve")

    assert response.status_code == 404
