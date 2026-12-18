import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


@pytest.fixture(autouse=True)
def _test_db(tmp_path, monkeypatch):
    """每个测试用独立的临时数据库。"""
    test_db_path = tmp_path / "qc.db"
    import qc.db as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", test_db_path)
    # 重新初始化连接缓存
    db_mod._local = type(db_mod._local)()
    db_mod.init_db()
    # 重建 JobStore 的数据库连接
    from qc.auth import ensure_admin
    from qc.settings import DEFAULT_FEATURE_FLAGS
    ensure_admin("test-admin-password")
    import main
    monkeypatch.setattr(main, "_feature_flags", dict(DEFAULT_FEATURE_FLAGS))


@pytest.fixture()
def client():
    """返回一个已登录 admin 的 TestClient。"""
    from main import app
    c = TestClient(app)
    resp = c.post("/api/auth/login", json={"username": "admin", "password": "test-admin-password"})
    assert resp.status_code == 200, f"登录失败: {resp.text}"
    token = resp.json()["token"]
    c.headers["Authorization"] = f"Bearer {token}"
    return c
