"""Authentication routes, composed with explicit application dependencies."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel


class LoginPayload(BaseModel):
    username: str
    password: str


class ChangePasswordPayload(BaseModel):
    old_password: str
    new_password: str


def create_router(
    *,
    login_is_limited: Callable[[Request], bool],
    record_failed_login: Callable[[Request], None],
    clear_failed_logins: Callable[[Request], None],
    verify_password: Callable[[str, str], dict[str, str] | None],
    create_token: Callable[..., str],
    revoke_token: Callable[[str], None],
    get_token_session_id: Callable[[str], str | None],
    change_password: Callable[[str, str, str], bool],
    create_session: Callable[..., Any],
    touch_session: Callable[[str], bool],
    get_current_user: Callable[[Request], dict[str, str]],
    new_session_id: Callable[[], str],
    browser_name: Callable[[str], str],
    device_name: Callable[[str], str],
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/auth/login")
    def auth_login(payload: LoginPayload, request: Request) -> dict[str, object]:
        if login_is_limited(request):
            raise HTTPException(status_code=429, detail="登录尝试过于频繁，请稍后再试。")
        user = verify_password(payload.username, payload.password)
        if user is None:
            record_failed_login(request)
            raise HTTPException(status_code=401, detail="用户名或密码错误。")
        clear_failed_logins(request)
        session_id = new_session_id()
        user_agent = request.headers.get("user-agent", "")
        create_session(
            session_id=session_id,
            username=user["username"],
            ip_address=request.client.host if request.client else "unknown",
            browser=browser_name(user_agent),
            platform=device_name(user_agent),
            user_agent=user_agent,
        )
        token = create_token(payload.username, session_id=session_id)
        return {"token": token, "user": user, "session_id": session_id}

    @router.get("/api/auth/me")
    def auth_me(request: Request) -> dict[str, object]:
        return {"user": get_current_user(request)}

    @router.post("/api/auth/logout")
    def auth_logout(request: Request) -> dict[str, object]:
        auth_header = request.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            revoke_token(auth_header[7:])
        return {"ok": True}

    @router.post("/api/auth/heartbeat")
    def auth_heartbeat(request: Request) -> dict[str, object]:
        get_current_user(request)
        auth_header = request.headers.get("authorization", "")
        token = auth_header[7:] if auth_header.startswith("Bearer ") else ""
        session_id = get_token_session_id(token)
        if not session_id or not touch_session(session_id):
            raise HTTPException(status_code=401, detail="会话已失效。")
        return {"ok": True}

    @router.post("/api/auth/change-password")
    def auth_change_pw(payload: ChangePasswordPayload, request: Request) -> dict[str, object]:
        user = get_current_user(request)
        if not change_password(user["username"], payload.old_password, payload.new_password):
            raise HTTPException(status_code=400, detail="旧密码错误。")
        return {"ok": True}

    return router
