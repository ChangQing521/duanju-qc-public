from fastapi.testclient import TestClient


def test_voice_clone_status_requires_authentication():
    from main import app

    response = TestClient(app).get("/api/voice-clone/status")

    assert response.status_code == 401


def test_voice_clone_status_exposes_engine_state_for_authenticated_user(client):
    response = client.get("/api/voice-clone/status")

    assert response.status_code == 200
    assert set(response.json()["engines"]) == {"qwen3"}


def test_voice_clone_generation_rejects_unknown_profile_before_work_is_scheduled(client):
    response = client.post(
        "/api/voice-clone/generate",
        json={"profile_id": "missing-profile", "text": "a sufficiently long synthesis request"},
    )

    assert response.status_code == 404


def test_voice_clone_generation_rejects_removed_engine_fields(client):
    response = client.post(
        "/api/voice-clone/generate",
        json={"profile_id": "missing-profile", "text": "a sufficiently long synthesis request", "engine": "legacy"},
    )

    assert response.status_code == 422


def test_non_admin_can_create_voice_profile(client, monkeypatch, tmp_path):
    """普通用户可创建音色档案。"""
    import io
    import time
    import uuid

    from fastapi.testclient import TestClient
    import main
    from qc import db as qc_db
    from qc.asr import Recognition

    username = f"voice_user_{uuid.uuid4().hex[:8]}"
    client.post("/api/admin/users", json={"username": username, "password": "pass123456"})

    user_client = TestClient(main.app)
    login_resp = user_client.post("/api/auth/login", json={"username": username, "password": "pass123456"})
    assert login_resp.status_code == 200
    user_client.headers["Authorization"] = f"Bearer {login_resp.json()['token']}"

    project = qc_db.create_script_project(title="权限测试剧本", source_name="test.srt", episodes=[], created_by="admin")
    qc_db.review_script_project(int(project["id"]), "approved", "admin")

    monkeypatch.setattr(main, "VOICE_REFERENCE_DIR", tmp_path / "voice_ref")

    def fake_recognize(_audio_path, progress_callback=None):
        return Recognition(text="参考文字稿")

    monkeypatch.setattr("qc.asr.recognize", fake_recognize)

    response = user_client.post(
        "/api/voice-clone/profiles",
        data={"project_id": str(project["id"]), "character_name": "测试角色"},
        files={"reference_audio": ("ref.wav", io.BytesIO(b"RIFFxxxxWAVE"), "audio/wav")},
    )

    assert response.status_code == 202
    job_id = response.json()["job_id"]
    for _ in range(60):
        job = user_client.get(f"/api/qc/jobs/{job_id}").json()
        if job["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.05)
    assert job["status"] == "completed", job
    profile = job["result"]["profile"]
    profile_id = profile["id"]
    assert profile["character_name"] == "测试角色"

    # 编辑与删除在普通用户测试中覆盖（见 test_non_admin_can_edit_and_delete_voice_profile）


def test_non_admin_can_edit_and_delete_voice_profile(client, monkeypatch, tmp_path):
    """普通用户同样可编辑/删除团队音色档案。"""
    import io
    import time
    import uuid

    from fastapi.testclient import TestClient
    import main
    from qc import db as qc_db
    from qc.asr import Recognition

    username = f"voice_user_{uuid.uuid4().hex[:8]}"
    client.post("/api/admin/users", json={"username": username, "password": "pass123456"})

    user_client = TestClient(main.app)
    login_resp = user_client.post("/api/auth/login", json={"username": username, "password": "pass123456"})
    assert login_resp.status_code == 200
    user_client.headers["Authorization"] = f"Bearer {login_resp.json()['token']}"

    project = qc_db.create_script_project(title="权限测试剧本", source_name="test.srt", episodes=[], created_by="admin")
    qc_db.review_script_project(int(project["id"]), "approved", "admin")

    monkeypatch.setattr(main, "VOICE_REFERENCE_DIR", tmp_path / "voice_ref")

    def fake_recognize(_audio_path, progress_callback=None):
        return Recognition(text="参考文字稿")

    monkeypatch.setattr("qc.asr.recognize", fake_recognize)

    created = user_client.post(
        "/api/voice-clone/profiles",
        data={"project_id": str(project["id"]), "character_name": "测试角色"},
        files={"reference_audio": ("ref.wav", io.BytesIO(b"RIFFxxxxWAVE"), "audio/wav")},
    )
    assert created.status_code == 202
    job_id = created.json()["job_id"]
    for _ in range(60):
        job = user_client.get(f"/api/qc/jobs/{job_id}").json()
        if job["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.05)
    assert job["status"] == "completed", job
    profile_id = job["result"]["profile"]["id"]

    update = user_client.put(
        f"/api/voice-clone/profiles/{profile_id}",
        json={"character_name": "改名", "reference_text": "新文字稿"},
    )
    assert update.status_code == 200
    assert update.json()["profile"]["character_name"] == "改名"

    assert user_client.delete(f"/api/voice-clone/profiles/{profile_id}").status_code == 200
