from pathlib import Path
import io
import zipfile

from fastapi.testclient import TestClient

from main import app
from qc.jobs import JobStore, JobStatus


def test_job_result_serializes_subtitle_correction():
    from qc.srt_writer import SubtitleCorrection

    store = JobStore()
    job = store.create(["字幕校对"], user_id="admin")
    store.complete(
        job.id,
        {
            "correction": SubtitleCorrection.create(
                1, ["typo"], "错字", ["正字"], "剧本依据"
            )
        },
    )

    saved = store.get(job.id)

    assert saved is not None
    assert saved.result["correction"]["corrected_segments"] == ["正字"]


def test_job_store_reports_progress_and_eta():
    store = JobStore()
    job = store.create(["视频画面检测", "字幕校对"])

    store.update_step(job.id, "视频画面检测", status="running", progress=0.25, eta_seconds=12)
    snapshot = store.get(job.id)

    assert snapshot is not None
    assert snapshot.status == JobStatus.RUNNING
    assert snapshot.progress == 0.125
    assert snapshot.eta_seconds == 12
    assert snapshot.steps[0].name == "视频画面检测"
    assert snapshot.steps[0].progress == 0.25


def test_job_store_exposes_custom_and_default_names():
    store = JobStore()

    named = store.create(["字幕校对"], name="episode-01.srt")
    unnamed = store.create(["字幕校对"])

    assert store.get(named.id).to_dict()["name"] == "episode-01.srt"
    assert store.get(unnamed.id).to_dict()["name"] == "未命名任务"


def test_job_store_lists_jobs_by_latest_update():
    store = JobStore()
    first = store.create(["字幕校对"], name="first.srt")
    second = store.create(["字幕校对"], name="second.srt")

    store.update_step(first.id, "字幕校对", status="running", progress=0.5)

    listed = store.list()
    assert [job.id for job in listed] == [first.id, second.id]


def test_terminal_job_cannot_be_overwritten_by_late_worker_result():
    store = JobStore()
    job = store.create(["检测"])
    store.start(job.id)
    assert store.cancel(job.id) is True

    store.complete(job.id, {"unexpected": True})
    store.fail(job.id, "late failure")
    saved = store.get(job.id)

    assert saved is not None
    assert saved.status == JobStatus.CANCELLED
    assert saved.result is None


def test_cancel_persists_after_store_is_recreated():
    first_store = JobStore()
    job = first_store.create(["检测"])
    first_store.start(job.id)

    restarted_store = JobStore()
    assert restarted_store.cancel(job.id) is True
    assert restarted_store.get(job.id).status == JobStatus.CANCELLED


def test_completed_steps_do_not_publish_job_before_result_is_available():
    store = JobStore()
    job = store.create(["检测"])
    store.start(job.id)
    store.update_step(job.id, "检测", status=JobStatus.COMPLETED, progress=1)

    assert store.get(job.id).status == JobStatus.RUNNING
    store.complete(job.id, {"published": True})
    assert store.get(job.id).status == JobStatus.COMPLETED


def test_api_accepts_video_only_job(client):
    response = client.post(
        "/api/qc/jobs",
        files={
            "video": ("sample.mp4", b"not a real video", "video/mp4"),
        },
    )

    assert response.status_code == 202
    payload = response.json()
    assert "job_id" in payload
    assert payload["features"] == ["video"]
    assert payload["name"] == "sample.mp4"


def test_api_accepts_srt_only_job(client):
    response = client.post(
        "/api/qc/jobs",
        files={
            "srt": (
                "sample.srt",
                b"1\n00:00:01,000 --> 00:00:03,000\nhello\n",
                "text/plain",
            ),
        },
    )

    assert response.status_code == 202
    payload = response.json()
    assert "job_id" in payload
    assert payload["status_url"].startswith("/api/qc/jobs/")
    assert payload["features"] == ["subtitle"]
    assert payload["name"] == "sample.srt"


def test_api_lists_jobs_with_names(client):
    response = client.post(
        "/api/qc/jobs",
        files={
            "srt": (
                "listed.srt",
                b"1\n00:00:01,000 --> 00:00:03,000\nhello\n",
                "text/plain",
            ),
        },
    )
    created = response.json()

    response = client.get("/api/qc/jobs")

    assert response.status_code == 200
    payload = response.json()
    matching = [job for job in payload["jobs"] if job["job_id"] == created["job_id"]]
    assert matching
    assert matching[0]["name"] == "listed.srt"
    assert "created_at" in matching[0]
    assert "updated_at" in matching[0]


def test_api_rejects_job_without_files(client):
    response = client.post("/api/qc/jobs", files={})

    assert response.status_code == 400
    assert response.json()["detail"] == "请至少上传视频或 SRT 字幕。"


def test_missing_job_returns_json_error(client):
    response = client.get("/api/qc/jobs/missing")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["detail"] == "任务不存在。"


def test_deepseek_settings_endpoint_round_trip(client, tmp_path, monkeypatch):
    from qc.settings import SettingsStore

    test_store = SettingsStore(tmp_path / "settings.json")
    monkeypatch.setattr("main.settings_store", test_store)

    response = client.put(
        "/api/settings/deepseek",
        json={
            "api_key": "sk-test-abcdef",
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-v4-flash",
        },
    )

    assert response.status_code == 200
    assert response.json()["configured"] is True
    assert response.json()["api_key_masked"] == "sk-****cdef"

    response = client.get("/api/settings/deepseek")
    assert response.status_code == 200
    assert response.json()["configured"] is True
    assert response.json()["api_key_masked"] == "sk-****cdef"


def test_deepseek_settings_endpoint_can_preserve_existing_key(client, tmp_path, monkeypatch):
    from qc.settings import DeepSeekSettings, SettingsStore

    test_store = SettingsStore(tmp_path / "settings.json")
    test_store.save_deepseek(DeepSeekSettings(api_key="sk-test-abcdef"))
    monkeypatch.setattr("main.settings_store", test_store)

    response = client.put(
        "/api/settings/deepseek",
        json={
            "api_key": "",
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-v4-pro",
            "preserve_api_key": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["configured"] is True
    assert response.json()["api_key_masked"] == "sk-****cdef"
    assert test_store.load_deepseek().api_key == "sk-test-abcdef"
    assert test_store.load_deepseek().base_url == "https://api.deepseek.com"
    assert test_store.load_deepseek().model == "deepseek-v4-pro"


def test_rewrite_rules_endpoint_round_trip(client, tmp_path, monkeypatch):
    from qc.settings import SettingsStore

    test_store = SettingsStore(tmp_path / "settings.json")
    monkeypatch.setattr("main.settings_store", test_store)

    response = client.put(
        "/api/settings/rewrite-rules",
        json={"rules": [{"source": "垃圾", "target": "拙物"}, {"source": "杀", "target": "噶"}]},
    )

    assert response.status_code == 200
    assert response.json() == {"rules": [{"source": "垃圾", "target": "拙物"}, {"source": "杀", "target": "噶"}]}

    response = client.get("/api/settings/rewrite-rules")
    assert response.status_code == 200
    assert response.json() == {"rules": [{"source": "垃圾", "target": "拙物"}, {"source": "杀", "target": "噶"}]}


def test_run_job_passes_rewrite_rules_to_ai_report(tmp_path, monkeypatch):
    from main import _run_job, jobs
    from qc.settings import RewriteRule, SettingsStore
    from unittest.mock import Mock

    store = SettingsStore(tmp_path / "settings.json")
    store.save_rewrite_rules([RewriteRule(source="垃圾", target="拙物")])
    monkeypatch.setattr("main.settings_store", store)
    job = jobs.create(["字幕校对", "AI 字幕校对"])

    captured = {}

    service = Mock()

    def fake_proofread(*, srt_text, script_text, max_chars, hotwords, use_ai, rewrite_rules):
        captured["rewrite_rules"] = rewrite_rules
        return {
            "schema_version": "2.0",
            "status": "success",
            "corrected_srt": "",
            "subtitles": [],
            "corrections": [],
            "diagnostics": {},
            "error": None,
        }

    service.proofread.side_effect = fake_proofread
    monkeypatch.setattr("qc.agents.integration.get_service", lambda: service)

    _run_job(
        job.id,
        video_path=None,
        srt_text="1\n00:00:01,000 --> 00:00:03,000\n垃圾\n",
        script_text="垃圾",
        use_ai=True,
    )

    assert captured["rewrite_rules"] == [RewriteRule(source="垃圾", target="拙物")]


def test_api_rejects_ai_subtitle_job_without_script_text(client, tmp_path, monkeypatch):
    from qc.settings import DeepSeekSettings, SettingsStore

    test_store = SettingsStore(tmp_path / "settings.json")
    test_store.save_deepseek(DeepSeekSettings(api_key="sk-test"))
    monkeypatch.setattr("main.settings_store", test_store)

    response = client.post(
        "/api/qc/jobs",
        data={"use_ai": "true", "script_text": ""},
        files={
            "srt": (
                "sample.srt",
                b"1\n00:00:01,000 --> 00:00:03,000\nhello\n",
                "text/plain",
            ),
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "请先粘贴剧本文本。"


def test_api_rejects_ai_subtitle_job_without_deepseek_key(client, tmp_path, monkeypatch):
    from qc.settings import SettingsStore

    monkeypatch.setattr("main.settings_store", SettingsStore(tmp_path / "settings.json"))

    response = client.post(
        "/api/qc/jobs",
        data={"use_ai": "true", "script_text": "hello"},
        files={
            "srt": (
                "sample.srt",
                b"1\n00:00:01,000 --> 00:00:03,000\nhello\n",
                "text/plain",
            ),
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "请先在 AI 设置中填写 API Key。"


def test_run_job_includes_v2_subtitle_qc(monkeypatch):
    from main import _run_job, jobs
    from unittest.mock import Mock

    job = jobs.create(["字幕校对", "AI 字幕校对"])

    service = Mock()
    service.proofread.return_value = {
        "schema_version": "2.0",
        "status": "success",
        "corrected_srt": "1\n00:00:01,000 --> 00:00:03,000\n正字\n",
        "subtitles": [],
        "corrections": [
            {
                "subtitle_index": 1,
                "issue_types": ["typo"],
                "original_text": "错字",
                "corrected_segments": ["正字"],
                "reason": "剧本依据。",
                "agent": "semantic",
            }
        ],
        "diagnostics": {},
        "error": None,
    }
    monkeypatch.setattr("qc.agents.integration.get_service", lambda: service)

    def fake_ai_report(srt_text, *, script_text, settings, rewrite_rules):
        return {
            "ai_subtitle_issues": [
                {
                    "subtitle_index": 1,
                    "issue_types": ["typo"],
                    "original_text": "错字",
                    "corrected_segments": ["正字"],
                    "reason": "剧本依据。",
                    "split_count": 1,
                }
            ],
            "corrected_subtitles": [],
            "corrected_srt": "1\n00:00:01,000 --> 00:00:03,000\n正字\n",
        }

    _run_job(
        job.id,
        video_path=None,
        srt_text="1\n00:00:01,000 --> 00:00:03,000\n错字\n",
        script_text="正字",
        use_ai=True,
    )

    snapshot = jobs.get(job.id)
    assert snapshot is not None
    assert snapshot.result["subtitle_qc"]["corrections"][0]["corrected_segments"] == ["正字"]
    assert "正字" in snapshot.result["subtitle_qc"]["corrected_srt"]


def test_deepseek_test_endpoint_requires_configured_key(client, tmp_path, monkeypatch):
    from qc.settings import SettingsStore

    monkeypatch.setattr("main.settings_store", SettingsStore(tmp_path / "settings.json"))

    response = client.post("/api/settings/deepseek/test")

    assert response.status_code == 400
    assert response.json()["detail"] == "请先在 AI 设置中填写 API Key。"


def test_deepseek_test_endpoint_uses_client(client, monkeypatch, tmp_path):
    from qc.settings import DeepSeekSettings, SettingsStore

    store = SettingsStore(tmp_path / "settings.json")
    store.save_deepseek(DeepSeekSettings(api_key="sk-test"))
    monkeypatch.setattr("main.settings_store", store)

    class FakeClient:
        def proofread_batch(self, *, settings, script_text, entries):
            return type("Result", (), {"corrections": {}, "errors": []})()

    monkeypatch.setattr("main.DeepSeekClient", lambda: FakeClient())

    response = client.post("/api/settings/deepseek/test")

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_auth_login_and_me(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json()["user"]["username"] == "admin"


def test_admin_create_user_and_login(client):
    import uuid
    username = f"testuser_{uuid.uuid4().hex[:8]}"
    # 管理员创建用户
    resp = client.post("/api/admin/users", json={"username": username, "password": "test123456"})
    assert resp.status_code == 200
    assert resp.json()["user"]["username"] == username

    # 新用户登录
    c = TestClient(app)
    resp = c.post("/api/auth/login", json={"username": username, "password": "test123456"})
    assert resp.status_code == 200
    token = resp.json()["token"]

    # 用 token 访问
    c.headers["Authorization"] = f"Bearer {token}"
    resp = c.get("/api/auth/me")
    assert resp.status_code == 200
    assert resp.json()["user"]["username"] == username


def test_non_admin_cannot_create_user():
    import uuid
    c = TestClient(app)
    # 先创建一个普通用户
    username = f"regular_{uuid.uuid4().hex[:8]}"
    admin_resp = c.post("/api/auth/login", json={"username": "admin", "password": "test-admin-password"})
    c.headers["Authorization"] = f"Bearer {admin_resp.json()['token']}"
    c.post("/api/admin/users", json={"username": username, "password": "test123456"})

    # 用普通用户登录
    user_resp = c.post("/api/auth/login", json={"username": username, "password": "test123456"})
    c.headers["Authorization"] = f"Bearer {user_resp.json()['token']}"

    # 尝试创建用户（应被拒绝）
    resp = c.post("/api/admin/users", json={"username": "hacker", "password": "test123456"})
    assert resp.status_code == 403


def test_auth_rejects_wrong_password():
    c = TestClient(app)
    resp = c.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert resp.status_code == 401


def test_auth_rejects_unauthenticated():
    c = TestClient(app)
    resp = c.get("/api/qc/jobs")
    assert resp.status_code == 401


def test_job_isolation_between_users(client):
    import uuid
    c2 = TestClient(app)

    # 管理员创建用户 2
    username2 = f"isolated_{uuid.uuid4().hex[:8]}"
    client.post("/api/admin/users", json={"username": username2, "password": "pass123456"})

    # 用户 2 登录
    r2 = c2.post("/api/auth/login", json={"username": username2, "password": "pass123456"})
    c2.headers["Authorization"] = f"Bearer {r2.json()['token']}"

    # 用户 1（admin）创建任务
    client.post("/api/qc/jobs", files={"srt": ("a.srt", b"1\n00:00:01,000 --> 00:00:03,000\nhello\n", "text/plain")})

    # 用户 2 看不到用户 1 的任务
    resp = c2.get("/api/qc/jobs")
    assert resp.status_code == 200
    assert len(resp.json()["jobs"]) == 0


def test_download_selected_corrected_srt_only_includes_current_user_jobs(client):
    import uuid
    from main import jobs

    username = f"srt_user_{uuid.uuid4().hex[:8]}"
    client.post("/api/admin/users", json={"username": username, "password": "pass123456"})

    user_client = TestClient(app)
    login_resp = user_client.post("/api/auth/login", json={"username": username, "password": "pass123456"})
    user_client.headers["Authorization"] = f"Bearer {login_resp.json()['token']}"

    admin_job = jobs.create(["AI 字幕校对"], name="admin_episode.srt", user_id="admin")
    jobs.complete(
        admin_job.id,
        {
            "summary": {},
            "corrected_srt": "1\n00:00:01,000 --> 00:00:02,000\nadmin only\n",
        },
    )
    user_job = jobs.create(["AI 字幕校对"], name="user_episode.srt", user_id=username)
    jobs.complete(
        user_job.id,
        {
            "summary": {},
            "corrected_srt": "1\n00:00:01,000 --> 00:00:02,000\nuser only\n",
        },
    )

    response = user_client.post(
        "/api/download-corrected-srt",
        json={"job_ids": [admin_job.id, user_job.id]},
    )

    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as zf:
        names = zf.namelist()
        contents = {name: zf.read(name).decode("utf-8") for name in names}

    assert names == ["user_episode.srt"]
    assert "user only" in contents["user_episode.srt"]
    assert "admin only" not in contents["user_episode.srt"]


def test_download_selected_corrected_srt_keeps_latest_same_name_without_folders(client):
    from main import jobs
    from qc import db as qc_db

    def complete_job(content: str):
        job = jobs.create(["AI 字幕校对"], name="episode.srt", user_id="admin")
        jobs.complete(
            job.id,
            {
                "summary": {},
                "corrected_srt": f"1\n00:00:01,000 --> 00:00:02,000\n{content}\n",
            },
        )
        return job

    old_job = complete_job("旧版本")
    new_job = complete_job("最新版本")

    response = client.post(
        "/api/download-corrected-srt",
        json={"job_ids": [old_job.id, new_job.id]},
    )

    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as zf:
        srt_names = [name for name in zf.namelist() if name.endswith(".srt")]
        contents = {name: zf.read(name).decode("utf-8") for name in srt_names}

    assert srt_names == ["episode.srt"]
    assert contents == {"episode.srt": "1\n00:00:01,000 --> 00:00:02,000\n最新版本\n"}


def test_status_counts_are_scoped_to_current_user(client):
    import uuid
    from main import jobs

    username = f"status_user_{uuid.uuid4().hex[:8]}"
    client.post("/api/admin/users", json={"username": username, "password": "pass123456"})

    admin_job = jobs.create(["字幕校对"], name="admin_running.srt", user_id="admin")
    jobs.start(admin_job.id)
    user_job = jobs.create(["字幕校对"], name="user_running.srt", user_id=username)
    jobs.start(user_job.id)

    user_client = TestClient(app)
    login_resp = user_client.post("/api/auth/login", json={"username": username, "password": "pass123456"})
    user_client.headers["Authorization"] = f"Bearer {login_resp.json()['token']}"

    user_status = user_client.get("/api/status")
    admin_status = client.get("/api/status")

    assert user_status.status_code == 200
    assert user_status.json()["running_jobs"] == 1
    assert user_status.json()["total_jobs"] == 1
    assert admin_status.status_code == 200
    assert admin_status.json()["running_jobs"] >= 2
    assert admin_status.json()["total_jobs"] >= 2


def test_confirmation_confirm_true_wakes_waiter_with_retry():
    import threading

    store = JobStore()
    job = store.create(["字幕校对"])
    store.start(job.id)
    store.request_confirmation(job.id, "ai_retry", {"agent_name": "semantic"})

    result: dict[str, object] = {}

    def worker() -> None:
        result["confirmed"] = store.wait_for_confirmation(job.id, timeout=10)

    thread = threading.Thread(target=worker)
    thread.start()
    # 事件已由 request_confirmation 创建；即使 worker 尚未进入 wait，
    # event.set() 后 wait 也会立即返回，不存在竞态
    store.confirm(job.id, True)
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert result["confirmed"] is True
    snapshot = store.get(job.id)
    assert snapshot.status == JobStatus.RUNNING
    # SQLite 以 0/1 存储布尔，读回为 0（falsy）即表示已清除确认标记
    assert not snapshot.needs_confirmation


def test_confirmation_confirm_false_fails_job_and_wakes_waiter():
    import threading

    store = JobStore()
    job = store.create(["字幕校对"])
    store.start(job.id)
    store.request_confirmation(job.id, "ai_retry", {"agent_name": "semantic"})

    result: dict[str, object] = {}

    def worker() -> None:
        result["confirmed"] = store.wait_for_confirmation(job.id, timeout=10)

    thread = threading.Thread(target=worker)
    thread.start()
    store.confirm(job.id, False)
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert result["confirmed"] is False
    assert store.get(job.id).status == JobStatus.FAILED


def test_confirmation_wait_times_out_without_decision():
    from time import monotonic

    store = JobStore()
    job = store.create(["字幕校对"])
    store.start(job.id)
    store.request_confirmation(job.id, "ai_retry", {"agent_name": "semantic"})

    started = monotonic()
    assert store.wait_for_confirmation(job.id, timeout=0.3) is False
    assert monotonic() - started >= 0.25


def test_confirmation_wait_wakes_early_when_job_cancelled():
    import threading

    store = JobStore()
    job = store.create(["字幕校对"])
    store.start(job.id)
    store.request_confirmation(job.id, "ai_retry", {"agent_name": "semantic"})

    result: dict[str, object] = {}

    def worker() -> None:
        result["confirmed"] = store.wait_for_confirmation(job.id, timeout=10)

    thread = threading.Thread(target=worker)
    thread.start()
    store.cancel(job.id)
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert result["confirmed"] is False
    assert store.get(job.id).status == JobStatus.CANCELLED
