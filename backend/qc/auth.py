"""用户认证模块（SQLite 存储）。

密码哈希：hashlib.pbkdf2_hmac
会话管理：内存 token（重启失效，可接受）
用户数据：SQLite 持久化
"""
from __future__ import annotations

import hashlib
import logging
import os
import secrets
import threading
import time
from typing import Any

from qc import db

logger = logging.getLogger(__name__)

TOKEN_TTL = 86400 * 7  # 7 天
MIN_PASSWORD_LENGTH = 6
# Perform the same expensive derivation for unknown accounts so login timing
# does not reveal whether a username exists.
_DUMMY_SALT = "0" * 32

_lock = threading.Lock()
_tokens: dict[str, dict[str, Any]] = {}


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()


def _generate_salt() -> str:
    return secrets.token_hex(16)


# 弱口令黑名单：禁止把广为人知的默认口令当作初始管理员密码。
_WEAK_PASSWORDS = frozenset({
    "admin123", "666666", "123456", "password", "admin", "12345678",
    "111111", "888888", "qwerty", "abc123", "123123",
})


def ensure_admin(initial_password: str | None = None) -> bool:
    """确保 admin 账号存在（首次启动）。"""
    if db.get_user("admin") is not None:
        return False
    password = (initial_password or os.environ.get("QC_INITIAL_ADMIN_PASSWORD") or "").strip()
    if not password:
        raise ValueError(
            "首次启动必须设置 QC_INITIAL_ADMIN_PASSWORD 环境变量（至少 "
            f"{MIN_PASSWORD_LENGTH} 个字符），系统不再使用默认管理员口令。"
        )
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"QC_INITIAL_ADMIN_PASSWORD must contain at least {MIN_PASSWORD_LENGTH} characters")
    if password.lower() in _WEAK_PASSWORDS:
        raise ValueError("QC_INITIAL_ADMIN_PASSWORD 过于常见，请使用更强的初始管理员口令。")
    salt = _generate_salt()
    return db.create_user("admin", _hash_password(password, salt), salt, role="admin") is not None


def get_user(username: str) -> dict[str, Any] | None:
    return db.get_user(username)


def verify_password(username: str, password: str) -> dict[str, Any] | None:
    user = db.get_user(username)
    if user is None:
        _hash_password(password, _DUMMY_SALT)
        return None
    expected = _hash_password(password, user["salt"])
    if not secrets.compare_digest(expected, user.get("password_hash", "")):
        return None
    return {"username": user["username"], "role": user["role"]}


def create_user(username: str, password: str, role: str = "user") -> dict[str, Any] | None:
    salt = _generate_salt()
    return db.create_user(username, _hash_password(password, salt), salt, role)


def list_users() -> list[dict[str, Any]]:
    return db.list_users()


def change_password(username: str, old_password: str, new_password: str) -> bool:
    if len(new_password) < MIN_PASSWORD_LENGTH:
        return False
    user = db.get_user(username)
    if user is None:
        return False
    expected = _hash_password(old_password, user["salt"])
    if not secrets.compare_digest(expected, user.get("password_hash", "")):
        return False
    salt = _generate_salt()
    result = db.update_user_password(username, _hash_password(new_password, salt), salt)
    if result:
        # 改密后撤销所有旧 token
        revoke_all_tokens(username)
    return result


def revoke_all_tokens(username: str) -> int:
    """撤销指定用户的所有 token。"""
    with _lock:
        to_remove = [t for t, info in _tokens.items() if info["username"] == username]
        session_ids = [str(_tokens[t].get("session_id") or "") for t in to_remove]
        for token in to_remove:
            del _tokens[token]
    for session_id in session_ids:
        if session_id:
            db.close_browser_session(session_id)
    return len(to_remove)


def delete_user(username: str) -> bool:
    """删除用户并立即吊销其全部会话 token。"""
    result = db.delete_user(username)
    if result:
        revoke_all_tokens(username)
    return result


def reset_password(username: str, new_password: str) -> bool:
    """管理员重置密码（不需要旧密码）。"""
    if len(new_password) < MIN_PASSWORD_LENGTH:
        return False
    if db.get_user(username) is None:
        return False
    salt = _generate_salt()
    result = db.update_user_password(username, _hash_password(new_password, salt), salt)
    if result:
        revoke_all_tokens(username)
    return result


# ── Token 管理（内存，重启失效）──

def create_token(username: str, session_id: str = "") -> str:
    user = db.get_user(username)
    if user is None:
        return ""
    token = secrets.token_urlsafe(32)
    with _lock:
        _tokens[token] = {
            "username": username,
            "role": user.get("role", "user"),
            "session_id": session_id,
            "expires_at": time.time() + TOKEN_TTL,
        }
    return token


def verify_token(token: str) -> dict[str, Any] | None:
    with _lock:
        info = _tokens.get(token)
        if info is None:
            return None
        if info["expires_at"] < time.time():
            del _tokens[token]
            if info.get("session_id"):
                db.close_browser_session(info["session_id"], status="expired")
            return None
        return {"username": info["username"], "role": info["role"]}


def get_token_session_id(token: str) -> str:
    with _lock:
        info = _tokens.get(token)
        if info is None or info["expires_at"] < time.time():
            return ""
        return str(info.get("session_id") or "")


def revoke_token(token: str) -> None:
    with _lock:
        info = _tokens.pop(token, None)
    if info and info.get("session_id"):
        db.close_browser_session(info["session_id"])


def cleanup_expired_tokens() -> int:
    now = time.time()
    with _lock:
        expired = [t for t, info in _tokens.items() if info["expires_at"] < now]
        expired_sessions = [str(_tokens[t].get("session_id") or "") for t in expired]
        for token in expired:
            del _tokens[token]
    for session_id in expired_sessions:
        if session_id:
            db.close_browser_session(session_id, status="expired", now=now)
    return len(expired)
