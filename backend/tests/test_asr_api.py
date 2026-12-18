from fastapi.testclient import TestClient


def test_qc_job_srt_download_supports_chinese_job_names(client):
    """中文任务名的 SRT 下载不再触发 latin-1 响应头编码错误。"""
    from main import jobs
    from qc.jobs import JobStatus

    job = jobs.create(["音频提取"], name="4 · 第四集", user_id="admin", device="test", client_ip="127.0.0.1")
    jobs.complete(job.id, {"corrected_srt": "1\n00:00:00,000 --> 00:00:01,000\n测试字幕\n"})

    response = client.get(f"/api/qc/jobs/{job.id}/srt")
    assert response.status_code == 200
    assert "filename*" in response.headers["content-disposition"]
    assert "测试字幕" in response.text


def test_video_to_srt_requires_authentication():
    from main import app

    response = TestClient(app).post(
        "/api/video-to-srt",
        files={"video": ("sample.mp4", b"not-a-video", "video/mp4")},
    )

    assert response.status_code == 401


def test_video_to_srt_rejects_invalid_subtitle_width_before_work_is_scheduled(client):
    response = client.post(
        "/api/video-to-srt",
        data={"max_chars": "1"},
        files={"video": ("sample.mp4", b"not-a-video", "video/mp4")},
    )

    assert response.status_code == 400


def test_video_to_srt_rejects_unknown_script_episode(client):
    response = client.post(
        "/api/video-to-srt",
        data={"script_episode_id": "999999"},
        files={"video": ("sample.wav", b"not-a-wave", "audio/wav")},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "关联的剧本分集不存在。"


def test_video_to_srt_binds_an_approved_script_episode(client, monkeypatch):
    import main
    from qc import db

    created = client.post(
        "/api/split-script",
        files={"file": ("approved.txt", "第一集\n角色：这是校对文本".encode("utf-8"), "text/plain")},
    ).json()
    project_id = created["project"]["id"]
    assert client.post(f"/api/scripts/{project_id}/review").status_code == 200
    episode_id = client.get(f"/api/scripts/{project_id}/episodes").json()["episodes"][0]["id"]

    scheduled = {}

    async def fake_start(job_id, video_path, use_ai=False, script_text="", hotwords="", max_chars=9, *, language="Chinese"):
        scheduled.update(job_id=job_id, use_ai=use_ai, script_text=script_text, video_path=video_path)

    monkeypatch.setattr(main, "_start_asr_job", fake_start)
    response = client.post(
        "/api/video-to-srt",
        data={"script_episode_id": str(episode_id), "timeline_name": "第01集", "max_chars": "9"},
        files={"video": ("episode.wav", b"wave-data", "audio/wav")},
    )

    assert response.status_code == 202
    assert response.json()["script_episode_id"] == episode_id
    assert response.json()["timeline_name"] == "第01集"
    stored = db.get_job(response.json()["job_id"])
    assert stored["original_params"]["script_episode_id"] == episode_id
    assert stored["original_params"]["use_ai"] is True
    assert "这是校对文本" in stored["original_params"]["script_text"]


def test_video_to_srt_uses_selected_language_without_script_and_retries(client, monkeypatch):
    import main
    from qc import db

    scheduled = []

    async def fake_start(job_id, _video_path, use_ai, script_text, *, hotwords, max_chars, language):
        scheduled.append((job_id, use_ai, script_text, language))

    monkeypatch.setattr(main, "_start_asr_job", fake_start)
    monkeypatch.setattr(main, "_feature_flags", {"video_to_srt": True, "ai_subtitle": False})
    response = client.post(
        "/api/video-to-srt",
        data={"language": "english", "timeline_name": "Episode 1", "max_chars": "30"},
        files={"video": ("episode.wav", b"wave-data", "audio/wav")},
    )
    assert response.status_code == 202
    task = response.json()
    job_id = task["job_id"]
    assert task["language"] == "English"
    assert task["script_episode_id"] is None
    stored = db.get_job(job_id)
    assert stored["original_params"]["language"] == "English"
    assert scheduled == [(job_id, False, "", "English")]

    main.jobs.fail(job_id, "Test failure")
    retry = client.post(f"/api/qc/jobs/{job_id}/retry")
    assert retry.status_code == 200
    assert scheduled[-1] == (retry.json()["job_id"], False, "", "English")

    failed = client.post(
        "/api/video-to-srt",
        data={"language": "not-supported"},
        files={"video": ("episode.wav", b"wave-data", "audio/wav")},
    )
    assert failed.status_code == 400


def test_qc_job_srt_download_preserves_multilingual_orthography(client):
    from main import jobs

    job = jobs.create(["音频提取"], name="Episode 1", user_id="admin")
    jobs.complete(job.id, {
        "corrected_srt": "1\n00:00:00,000 --> 00:00:01,000\nIt's ready!\n",
        "asr": {"requested_language": "English"},
    })
    response = client.get(f"/api/qc/jobs/{job.id}/srt")
    assert response.status_code == 200
    assert "It's ready!" in response.text
