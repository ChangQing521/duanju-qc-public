from fastapi.testclient import TestClient

from main import app


def test_browser_session_lifecycle_and_retention():
    from qc import db

    session = db.create_browser_session(
        session_id="session-1",
        username="admin",
        ip_address="127.0.0.1",
        browser="Chrome",
        platform="Windows",
        user_agent="test-agent",
        now=100.0,
    )

    assert session["status"] == "online"
    assert db.touch_browser_session("session-1", now=130.0)
    assert db.expire_browser_sessions(now=221.0) == 1
    assert db.get_browser_session("session-1")["status"] == "offline"
    assert db.delete_expired_browser_sessions(now=2_592_222.0) == 1


def test_login_heartbeat_and_logout_update_one_session():
    client = TestClient(app)
    login = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "test-admin-password"},
    )

    assert login.status_code == 200
    session_id = login.json()["session_id"]
    client.headers["Authorization"] = f"Bearer {login.json()['token']}"
    assert client.post("/api/auth/heartbeat").status_code == 200
    assert client.post("/api/auth/logout").status_code == 200

    from qc import db

    session = db.get_browser_session(session_id)
    assert session["status"] == "offline"
    assert session["logout_at"] is not None


def test_admin_sessions_are_filterable_and_private(client):
    response = client.get("/api/admin/sessions?status=online&page=1&page_size=20")

    assert response.status_code == 200
    payload = response.json()
    assert {"summary", "sessions", "pagination"} <= payload.keys()
    assert "user_agent" not in payload["sessions"][0]

    client.post("/api/admin/users", json={"username": "session-user", "password": "pass123456"})
    regular_client = TestClient(app)
    login = regular_client.post(
        "/api/auth/login", json={"username": "session-user", "password": "pass123456"}
    )
    regular_client.headers["Authorization"] = f"Bearer {login.json()['token']}"

    assert regular_client.get("/api/admin/sessions").status_code == 403


def test_revoking_all_tokens_closes_linked_browser_sessions():
    from qc import auth, db

    auth.create_user("session-user", "password123")
    db.create_browser_session(
        session_id="session-for-password-reset",
        username="session-user",
        ip_address="127.0.0.1",
        browser="Chrome",
        platform="Windows",
        user_agent="test-agent",
        now=100.0,
    )
    token = auth.create_token("session-user", "session-for-password-reset")

    assert auth.revoke_all_tokens("session-user") >= 1
    assert auth.verify_token(token) is None
    assert db.get_browser_session("session-for-password-reset")["status"] == "offline"
