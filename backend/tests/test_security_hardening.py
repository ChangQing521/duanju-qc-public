import uuid

from fastapi.testclient import TestClient


def _create_user(admin_client, password="pass123456"):
    username = f"security_{uuid.uuid4().hex[:10]}"
    response = admin_client.post(
        "/api/admin/users", json={"username": username, "password": password}
    )
    assert response.status_code == 200
    return username


def _login(username, password="pass123456"):
    from main import app

    client = TestClient(app)
    response = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200
    client.headers["Authorization"] = f"Bearer {response.json()['token']}"
    return client


def test_initial_admin_requires_explicit_password(monkeypatch):
    """不再使用默认口令：无密码时必须报错。"""
    from qc import auth

    created = []
    monkeypatch.setattr(auth.db, "get_user", lambda _username: None)
    monkeypatch.setattr(auth.db, "create_user", lambda *args, **kwargs: (created.append(args), {"username": "admin"})[1])

    # 无密码 → 报错
    import pytest
    with pytest.raises(ValueError, match="QC_INITIAL_ADMIN_PASSWORD"):
        auth.ensure_admin()

    # 弱口令 → 报错
    with pytest.raises(ValueError, match="过于常见"):
        auth.ensure_admin("admin123")

    # 显式强密码 → 成功
    assert auth.ensure_admin("Str0ng!Passw0rd") is True
    assert created[0][0] == "admin"


def test_login_rate_limit_blocks_brute_force_attempts(client):
    import main

    try:
        for _ in range(8):
            response = client.post("/api/auth/login", json={"username": "admin", "password": "wrong-password"})
            assert response.status_code == 401

        response = client.post("/api/auth/login", json={"username": "admin", "password": "wrong-password"})
        assert response.status_code == 429
    finally:
        # The application limiter is process-scoped; avoid leaking deliberate
        # failed attempts into unrelated tests.
        main._failed_logins.clear()


def test_admin_batch_requires_explicit_password(client):
    """批量建号不再有默认弱口令，必须显式提供密码。"""
    # 无 password 字段 → 422 (pydantic required)
    response = client.post("/api/admin/users/batch", json={"usernames": ["weak-user"]})
    assert response.status_code == 422

    # 显式密码 → 成功
    response = client.post(
        "/api/admin/users/batch", json={"usernames": ["batch-user"], "password": "ValidP@ss1"}
    )
    assert response.status_code == 200
    assert response.json()["created"][0]["username"] == "batch-user"

    # 密码太短 → 拒绝
    response = client.post(
        "/api/admin/users/batch", json={"usernames": ["short-password"], "password": "12345"}
    )
    assert response.status_code == 200
    assert response.json()["created"] == []
    assert response.json()["errors"][0]["reason"] == "密码至少 6 个字符"


def test_ai_settings_reject_private_https_endpoint(client):
    response = client.put(
        "/api/settings/deepseek",
        json={"api_key": "sk-test", "base_url": "https://127.0.0.1:8443", "model": "test"},
    )

    assert response.status_code == 400


def test_regular_user_cannot_change_global_rewrite_rules(client, monkeypatch, tmp_path):
    from qc.settings import SettingsStore

    monkeypatch.setattr("main.settings_store", SettingsStore(tmp_path / "settings.json"))
    username = _create_user(client)
    user_client = _login(username)

    response = user_client.put(
        "/api/settings/rewrite-rules",
        json={"rules": [{"source": "原文", "target": "篡改"}]},
    )

    assert response.status_code == 403


def test_regular_user_cannot_download_another_users_pending_script(client):
    project_response = client.post(
        "/api/split-script",
        files={"file": ("private.txt", "短剧标题\n第1集\n机密台词".encode(), "text/plain")},
    )
    assert project_response.status_code == 200
    episode_id = project_response.json()["episodes"][0]["id"]

    username = _create_user(client)
    user_client = _login(username)
    response = user_client.post("/api/download-episodes", json={"episodes": [{"id": episode_id}]})

    assert response.status_code == 403


def test_video_upload_over_limit_is_rejected_before_job_creation(client, monkeypatch):
    monkeypatch.setattr("main.MAX_VIDEO_UPLOAD_BYTES", 3)
    monkeypatch.setitem(__import__("main")._feature_flags, "video_to_srt", True)

    response = client.post(
        "/api/video-to-srt",
        files={"video": ("large.mp4", b"1234", "video/mp4")},
    )

    assert response.status_code == 413


def test_new_database_omits_billing_but_existing_accounts_still_work():
    from qc import auth, db

    conn = db._get_conn()
    assert "balance" not in {row[1] for row in conn.execute("PRAGMA table_info(users)")}
    assert conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name IN ('balance_logs', 'feature_prices')"
    ).fetchone() is None

    conn.execute("ALTER TABLE users ADD COLUMN balance REAL NOT NULL DEFAULT 0")
    conn.execute("UPDATE users SET balance = 25 WHERE username = 'admin'")
    conn.commit()
    db.init_db()

    assert "balance" not in auth.get_user("admin")
    assert auth.verify_password("admin", "test-admin-password") == {"username": "admin", "role": "admin"}
    assert auth.create_user("legacy-db-user", "test-user-password") is not None
    assert conn.execute("SELECT balance FROM users WHERE username = 'admin'").fetchone()[0] == 25


def test_removed_endpoints_are_absent_and_regular_users_can_submit_qc_jobs(client):
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert not any(path.startswith("/api/subtitle-removal/") for path in paths)
    assert {
        "/api/feature-prices",
        "/api/admin/feature-prices",
        "/api/balance",
        "/api/balance/logs",
        "/api/admin/balance/recharge",
        "/api/admin/users-with-balance",
        "/api/qr-code",
    }.isdisjoint(paths)

    username = _create_user(client)
    user_client = _login(username)
    me = user_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"user": {"username": username, "role": "user"}}

    users = client.get("/api/admin/users")
    assert users.status_code == 200
    accounts = {account["username"]: account for account in users.json()["users"]}
    assert "balance" not in accounts[username]

    response = user_client.post(
        "/api/qc/jobs",
        files={"srt": ("sample.srt", b"1\n00:00:01,000 --> 00:00:03,000\nhello\n", "text/plain")},
    )

    assert response.status_code == 202
    assert "charged" not in response.json()


def test_delete_separation_job_removes_output_directory(client, monkeypatch, tmp_path):
    from main import JOB_VIDEO_DIR, jobs

    monkeypatch.setattr("main.JOB_VIDEO_DIR", tmp_path)
    job = jobs.create(["人声分离"], name="cleanup.wav", user_id="admin")
    jobs.complete(job.id, {"files": {}})
    output_dir = tmp_path / job.id
    output_dir.mkdir()
    (output_dir / "vocals.wav").write_bytes(b"audio")

    response = client.delete(f"/api/qc/jobs/{job.id}")

    assert response.status_code == 200
    assert not output_dir.exists()
