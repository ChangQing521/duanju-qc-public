from types import SimpleNamespace

import main
from qc import db


def _episode(number: int) -> dict[str, object]:
    return {
        "index": number,
        "title": f"第{number}集",
        "filename": f"第{number:02d}集.txt",
        "content": f"第{number}集剧本文本",
        "line_count": 1,
        "char_count": 8,
    }


def _batch_item(filename: str, number: int) -> dict[str, object]:
    return {
        "filename": filename,
        "episode_no": number,
        "script_episode_id": number,
        "srt_text": "1\n00:00:00,000 --> 00:00:01,000\n测试\n",
        "max_chars": 9,
    }


def test_script_project_defaults_to_portrait_and_persists_landscape():
    portrait = db.create_script_project(
        title="旧剧本", source_name="old.txt", episodes=[_episode(1)], created_by="admin"
    )
    landscape = db.create_script_project(
        title="横屏剧本", source_name="wide.txt",
        episodes=[{**_episode(1), "content": "第1集横屏剧本文本", "char_count": 9}],
        created_by="admin", display_mode="landscape",
    )

    assert portrait["display_mode"] == "portrait"
    assert landscape["display_mode"] == "landscape"


def test_srt_batch_claims_items_and_tracks_completion():
    project = db.create_script_project(
        title="剧本", source_name="script.txt", episodes=[_episode(1)], created_by="admin"
    )
    batch = db.create_srt_batch("user", project["id"], [_batch_item("1.srt", 1)])

    item = db.claim_next_srt_batch_items("user", 1)[0]
    db.set_srt_batch_item_job(item["id"], "job-1")
    db.finish_srt_batch_item_for_job("job-1", "completed")

    assert db.get_srt_batch(batch["id"])["completed_count"] == 1
    assert db.get_srt_batch(batch["id"])["status"] == "completed"


def test_batch_preview_normalizes_numbers_and_marks_invalid_files(client):
    project = db.create_script_project(
        title="预览剧本", source_name="preview.txt", episodes=[_episode(1)], created_by="admin"
    )
    valid_srt = "1\n00:00:00,000 --> 00:00:01,000\n测试字幕\n"

    response = client.post(
        "/api/qc/batches/srt/preview",
        data={"project_id": str(project["id"])},
        files=[
            ("srt_files", ("001.srt", valid_srt, "application/x-subrip")),
            ("srt_files", ("wrong.srt", valid_srt, "application/x-subrip")),
        ],
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert items[0]["episode_no"] == 1
    assert items[0]["executable"] is True
    assert items[1]["executable"] is False


def test_batch_confirmation_creates_jobs_with_project_limit(client, monkeypatch):
    project = db.create_script_project(
        title="横屏剧本", source_name="wide.txt", episodes=[_episode(1)],
        created_by="admin", display_mode="landscape",
    )
    monkeypatch.setattr(main.settings_store, "load_deepseek", lambda: SimpleNamespace(configured=True))

    async def do_not_run_job(*args, **kwargs):
        return None

    monkeypatch.setattr(main, "_start_srt_only_job", do_not_run_job)
    response = client.post(
        "/api/qc/batches/srt",
        data={"project_id": str(project["id"])},
        files=[("srt_files", ("1.srt", "1\n00:00:00,000 --> 00:00:01,000\n测试\n", "application/x-subrip"))],
    )

    assert response.status_code == 202
    detail = client.get(f"/api/qc/batches/{response.json()['batch_id']}").json()
    assert detail["items"][0]["max_chars"] == 12
    assert detail["items"][0]["job_id"]
