import io
import zipfile

from qc.script_library import extract_script_paragraphs, infer_project_title, split_script_episodes
from fastapi.testclient import TestClient


SCRIPT_TEXT = """短剧标题
第一集
张三走进房间
李四看着他说话
第二集
真相终于揭开
"""


def test_extracts_docx_with_macro_enabled_main_content_type():
    from docx import Document

    regular_type = b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    macro_type = b"application/vnd.ms-word.document.macroEnabled.main+xml"
    original = io.BytesIO()
    document = Document()
    document.add_paragraph("短剧标题")
    document.add_paragraph("第一集")
    document.add_paragraph("张三走进房间")
    document.save(original)

    mislabeled = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(original.getvalue())) as source:
        with zipfile.ZipFile(mislabeled, "w") as target:
            for info in source.infolist():
                data = source.read(info.filename)
                if info.filename == "[Content_Types].xml":
                    data = data.replace(regular_type, macro_type)
                target.writestr(info, data)

    paragraphs = extract_script_paragraphs(mislabeled.getvalue(), "demo.docx")

    assert paragraphs == ["短剧标题", "第一集", "张三走进房间"]


def test_split_script_endpoint_accepts_macro_enabled_docx(client):
    from docx import Document

    regular_type = b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    macro_type = b"application/vnd.ms-word.document.macroEnabled.main+xml"
    original = io.BytesIO()
    document = Document()
    document.add_paragraph("script title")
    document.add_paragraph("episode content")
    document.save(original)

    mislabeled = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(original.getvalue())) as source:
        with zipfile.ZipFile(mislabeled, "w") as target:
            for info in source.infolist():
                data = source.read(info.filename)
                if info.filename == "[Content_Types].xml":
                    data = data.replace(regular_type, macro_type)
                target.writestr(info, data)

    response = client.post(
        "/api/split-script",
        files={"file": ("macro-metadata.docx", mislabeled.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1


def test_split_script_episodes_from_txt():
    paragraphs = extract_script_paragraphs(SCRIPT_TEXT.encode("utf-8"), "demo.txt")
    episodes = split_script_episodes(paragraphs)

    assert len(episodes) == 2
    assert episodes[0]["title"] == "第一集"
    assert "张三走进房间" in episodes[0]["content"]
    assert episodes[1]["filename"].startswith("第002集")
    assert infer_project_title("demo.txt") == "demo"


def test_split_script_endpoint_saves_project(client):
    response = client.post(
        "/api/split-script",
        files={"file": ("demo.txt", SCRIPT_TEXT.encode("utf-8"), "text/plain")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["project"]["title"] == "demo"
    assert payload["total"] == 2
    assert payload["episodes"][0]["title"] == "第一集"
    assert "content" not in payload["episodes"][0]

    projects = client.get("/api/scripts").json()["projects"]
    assert projects[0]["episode_count"] == 2

    episodes_resp = client.get(f"/api/scripts/{payload['project']['id']}/episodes")
    assert episodes_resp.status_code == 200
    episode_id = episodes_resp.json()["episodes"][0]["id"]

    episode_resp = client.get(f"/api/scripts/episodes/{episode_id}")
    assert episode_resp.status_code == 200
    assert "张三走进房间" in episode_resp.json()["episode"]["content"]


def test_split_script_endpoint_saves_landscape_mode(client):
    response = client.post(
        "/api/split-script",
        data={"display_mode": "landscape"},
        files={"file": ("wide.txt", SCRIPT_TEXT.encode("utf-8"), "text/plain")},
    )

    assert response.status_code == 200
    assert response.json()["project"]["display_mode"] == "landscape"


def test_duplicate_script_upload_is_rejected_even_when_filename_changes(client):
    first = client.post(
        "/api/split-script",
        files={"file": ("first-name.txt", SCRIPT_TEXT.encode("utf-8"), "text/plain")},
    )
    assert first.status_code == 200

    duplicate = client.post(
        "/api/split-script",
        files={"file": ("renamed-script.txt", SCRIPT_TEXT.encode("utf-8"), "text/plain")},
    )
    assert duplicate.status_code == 409
    assert "已经上传过" in duplicate.json()["detail"]
    assert len(client.get("/api/scripts").json()["projects"]) == 1


def test_delete_script_project_removes_episodes(client):
    created = client.post(
        "/api/split-script",
        files={"file": ("delete-me.txt", SCRIPT_TEXT.encode("utf-8"), "text/plain")},
    ).json()

    project_id = created["project"]["id"]
    response = client.delete(f"/api/scripts/{project_id}")

    assert response.status_code == 200
    assert response.json()["deleted"] is True
    assert client.get(f"/api/scripts/{project_id}/episodes").status_code == 404


def test_script_review_controls_visibility_for_other_users(client):
    from main import app
    from qc.auth import create_user

    created = client.post(
        "/api/split-script",
        files={"file": ("review-me.txt", SCRIPT_TEXT.encode("utf-8"), "text/plain")},
    ).json()
    project_id = created["project"]["id"]
    assert client.get("/api/scripts/pending").json()["count"] == 1

    assert create_user("viewer", "viewer-password") is not None
    viewer = TestClient(app)
    login = viewer.post("/api/auth/login", json={"username": "viewer", "password": "viewer-password"})
    assert login.status_code == 200
    viewer.headers["Authorization"] = f"Bearer {login.json()['token']}"

    assert viewer.get("/api/scripts/pending").status_code == 403
    assert viewer.get(f"/api/scripts/{project_id}/episodes").status_code == 403
    assert viewer.delete(f"/api/scripts/{project_id}").status_code == 403

    reviewed = client.post(f"/api/scripts/{project_id}/review")
    assert reviewed.status_code == 200
    assert reviewed.json() == {"success": True, "status": "approved"}
    assert viewer.get(f"/api/scripts/{project_id}/episodes").status_code == 200
