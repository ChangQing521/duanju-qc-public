"""Administrator user-management routes."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel


class RegisterPayload(BaseModel):
    username: str
    password: str


class BatchCreateUsersPayload(BaseModel):
    usernames: list[str]
    # 批量建号必须显式指定密码，不再提供默认弱口令。
    password: str


class ResetPasswordPayload(BaseModel):
    new_password: str


def create_router(
    *,
    require_admin: Callable[[Request], dict[str, str]],
    min_password_length: int,
    create_user: Callable[[str, str], dict[str, Any] | None],
    list_users: Callable[[], list[dict[str, Any]]],
    delete_user: Callable[[str], bool],
    reset_password: Callable[[str, str], bool],
    revoke_all_tokens: Callable[[str], Any],
    list_user_jobs: Callable[[str], list[dict[str, Any]]],
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/admin/users")
    def admin_create_user(payload: RegisterPayload, request: Request) -> dict[str, object]:
        require_admin(request)
        if len(payload.username) < 2 or len(payload.username) > 20:
            raise HTTPException(status_code=400, detail="用户名长度 2-20 个字符。")
        if len(payload.password) < min_password_length:
            raise HTTPException(status_code=400, detail=f"密码至少 {min_password_length} 个字符。")
        new_user = create_user(payload.username, payload.password)
        if new_user is None:
            raise HTTPException(status_code=409, detail="用户名已存在。")
        return {"user": new_user}

    @router.post("/api/admin/users/batch")
    def admin_batch_create_users(payload: BatchCreateUsersPayload, request: Request) -> dict[str, object]:
        require_admin(request)
        results: dict[str, list[Any]] = {"created": [], "skipped": [], "errors": []}
        for username in payload.usernames:
            username = username.strip()
            if not username:
                continue
            if len(username) < 2 or len(username) > 20:
                results["errors"].append({"username": username, "reason": "用户名长度 2-20 个字符"})
                continue
            if len(payload.password) < min_password_length:
                results["errors"].append({"username": username, "reason": f"密码至少 {min_password_length} 个字符"})
                continue
            new_user = create_user(username, payload.password)
            if new_user is None:
                results["skipped"].append(username)
            else:
                results["created"].append(new_user)
        return results

    @router.get("/api/admin/users")
    def admin_list_users(request: Request) -> dict[str, object]:
        require_admin(request)
        return {"users": list_users()}

    @router.delete("/api/admin/users/{username}")
    def admin_delete_user(username: str, request: Request) -> dict[str, object]:
        require_admin(request)
        if not delete_user(username):
            raise HTTPException(status_code=400, detail="无法删除该用户。")
        return {"ok": True}

    @router.get("/api/admin/users/{username}/jobs")
    def admin_get_user_jobs(username: str, request: Request) -> dict[str, object]:
        require_admin(request)
        return {"jobs": list_user_jobs(username), "username": username}

    @router.post("/api/admin/users/{username}/reset-password")
    def admin_reset_password(username: str, payload: ResetPasswordPayload, request: Request) -> dict[str, object]:
        require_admin(request)
        if len(payload.new_password) < min_password_length:
            raise HTTPException(status_code=400, detail=f"密码至少 {min_password_length} 个字符。")
        if not reset_password(username, payload.new_password):
            raise HTTPException(status_code=400, detail="无法重置密码。")
        revoke_all_tokens(username)
        return {"ok": True}

    return router
