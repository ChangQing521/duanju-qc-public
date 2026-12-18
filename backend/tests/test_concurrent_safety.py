# -*- coding: utf-8 -*-
"""并发安全测试：用户删除与 token 使用竞争。"""

from __future__ import annotations

import threading
import uuid

from fastapi.testclient import TestClient

from qc import auth as qc_auth
from qc import db as qc_db


def _unique_username(prefix: str = "tc") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def test_concurrent_user_deletion_invalidates_token():
    from main import app

    username = _unique_username("del")
    password = "pass-123456"
    assert qc_auth.create_user(username, password) is not None

    victim = TestClient(app)
    resp = victim.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    assert token
    # 删除前 token 有效
    assert qc_auth.verify_token(token) is not None

    delete_done = threading.Event()
    delete_error: list[BaseException] = []

    def delete_user_in_thread() -> None:
        try:
            admin = TestClient(app)
            login = admin.post(
                "/api/auth/login",
                json={"username": "admin", "password": "test-admin-password"},
            )
            assert login.status_code == 200, login.text
            admin.headers["Authorization"] = f"Bearer {login.json()['token']}"
            resp = admin.delete(f"/api/admin/users/{username}")
            assert resp.status_code == 200, resp.text
        except BaseException as exc:  # noqa: BLE001 - 传递到主线程断言
            delete_error.append(exc)
        finally:
            delete_done.set()

    try:
        worker = threading.Thread(target=delete_user_in_thread, daemon=True)
        worker.start()
        assert delete_done.wait(timeout=30), "删除线程超时"
        worker.join(timeout=5)
        assert not delete_error, f"删除用户失败: {delete_error}"

        # 用户已删除
        assert qc_db.get_user(username) is None
        # token 必须失效
        assert qc_auth.verify_token(token) is None, "删除用户后 token 仍有效"

        # API 层同样拒绝
        resp = victim.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401, f"删除后 /api/auth/me 应 401，实际 {resp.status_code}"
    finally:
        # 清理（用户可能已被删除）
        qc_auth.delete_user(username)
