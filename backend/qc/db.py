"""SQLite 统一存储层。

替代 users.json + job_history.json。
零外部依赖，Python 自带 sqlite3。
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import uuid
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from qc.runtime import runtime_paths
from qc.script_library import script_content_hash


logger = logging.getLogger(__name__)

DB_PATH = runtime_paths().database

_local = threading.local()


def _json_default(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, tuple):
        return list(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=_json_default)


def _get_conn() -> sqlite3.Connection:
    """每线程一个连接（SQLite 要求）。"""
    conn = getattr(_local, "conn", None)
    if conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")  # 增加到10秒
        conn.execute("PRAGMA auto_vacuum=INCREMENTAL")
        conn.execute("PRAGMA synchronous=NORMAL")  # 提高并发性能
        _local.conn = conn
    return conn


def init_db() -> None:
    """建表（幂等）。"""
    conn = _get_conn()

    # 先创建基础表（不包含索引）
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            username       TEXT PRIMARY KEY,
            password_hash  TEXT NOT NULL,
            salt           TEXT NOT NULL,
            role           TEXT NOT NULL DEFAULT 'user',
            created_at     REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS browser_sessions (
            id           TEXT PRIMARY KEY,
            username     TEXT NOT NULL,
            ip_address   TEXT NOT NULL,
            browser      TEXT NOT NULL,
            platform     TEXT NOT NULL,
            user_agent   TEXT NOT NULL,
            login_at     REAL NOT NULL,
            last_seen_at REAL NOT NULL,
            logout_at    REAL,
            status       TEXT NOT NULL CHECK(status IN ('online', 'offline', 'expired'))
        );

        CREATE TABLE IF NOT EXISTS jobs (
            id         TEXT PRIMARY KEY,
            name       TEXT NOT NULL,
            status     TEXT NOT NULL,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            steps      TEXT NOT NULL,
            result     TEXT,
            error      TEXT,
            device     TEXT DEFAULT '',
            client_ip  TEXT DEFAULT '',
            user_id    TEXT DEFAULT '',
            original_params TEXT,
            needs_confirmation INTEGER DEFAULT 0,
            confirmation_type TEXT,
            confirmation_data TEXT
        );

        CREATE TABLE IF NOT EXISTS script_projects (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            title          TEXT NOT NULL,
            source_name    TEXT DEFAULT '',
            episode_count  INTEGER NOT NULL DEFAULT 0,
            total_chars    INTEGER NOT NULL DEFAULT 0,
            created_by     TEXT DEFAULT '',
            display_mode   TEXT NOT NULL DEFAULT 'portrait',
            content_hash   TEXT NOT NULL DEFAULT '',
            created_at     REAL NOT NULL,
            updated_at     REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS script_episodes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id  INTEGER NOT NULL,
            episode_no  INTEGER NOT NULL,
            title       TEXT NOT NULL,
            filename    TEXT NOT NULL,
            content     TEXT NOT NULL,
            line_count  INTEGER NOT NULL DEFAULT 0,
            char_count  INTEGER NOT NULL DEFAULT 0,
            created_at  REAL NOT NULL,
            FOREIGN KEY(project_id) REFERENCES script_projects(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS srt_batches (
            id              TEXT PRIMARY KEY,
            user_id         TEXT NOT NULL,
            project_id      INTEGER NOT NULL,
            status          TEXT NOT NULL,
            total_count     INTEGER NOT NULL,
            valid_count     INTEGER NOT NULL,
            completed_count INTEGER NOT NULL DEFAULT 0,
            failed_count    INTEGER NOT NULL DEFAULT 0,
            created_at      REAL NOT NULL,
            updated_at      REAL NOT NULL,
            FOREIGN KEY(project_id) REFERENCES script_projects(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS srt_batch_items (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id          TEXT NOT NULL,
            filename          TEXT NOT NULL,
            episode_no        INTEGER NOT NULL,
            script_episode_id INTEGER NOT NULL,
            srt_text          TEXT NOT NULL,
            max_chars         INTEGER NOT NULL,
            status            TEXT NOT NULL,
            job_id            TEXT,
            error             TEXT DEFAULT '',
            created_at        REAL NOT NULL,
            updated_at        REAL NOT NULL,
            FOREIGN KEY(batch_id) REFERENCES srt_batches(id) ON DELETE CASCADE,
            FOREIGN KEY(script_episode_id) REFERENCES script_episodes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS voice_profiles (
            id             TEXT PRIMARY KEY,
            user_id        TEXT NOT NULL DEFAULT '',
            project_id     INTEGER,
            character_name TEXT NOT NULL DEFAULT '',
            created_by     TEXT NOT NULL DEFAULT '',
            name           TEXT NOT NULL,
            reference_path TEXT NOT NULL,
            reference_text TEXT NOT NULL DEFAULT '',
            created_at     REAL NOT NULL,
            updated_at     REAL NOT NULL,
            FOREIGN KEY(project_id) REFERENCES script_projects(id) ON DELETE CASCADE
        );
    """)
    conn.commit()

    # 迁移：添加新字段（如果不存在）
    _migrate_script_status(conn)
    _migrate_job_columns(conn)
    _migrate_script_content_hash(conn)
    _migrate_voice_profiles(conn)

    # 创建索引（在迁移之后，确保列存在）
    conn.executescript("""
        CREATE INDEX IF NOT EXISTS idx_jobs_user ON jobs(user_id);
        CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
        CREATE INDEX IF NOT EXISTS idx_jobs_user_status ON jobs(user_id, status);
        CREATE INDEX IF NOT EXISTS idx_browser_sessions_status_seen ON browser_sessions(status, last_seen_at DESC);
        CREATE INDEX IF NOT EXISTS idx_browser_sessions_username_seen ON browser_sessions(username, last_seen_at DESC);
        CREATE INDEX IF NOT EXISTS idx_script_projects_updated ON script_projects(updated_at);
        CREATE INDEX IF NOT EXISTS idx_script_projects_status ON script_projects(status);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_script_projects_content_hash
            ON script_projects(content_hash) WHERE content_hash <> '';
        CREATE INDEX IF NOT EXISTS idx_script_episodes_project ON script_episodes(project_id, episode_no);
        CREATE INDEX IF NOT EXISTS idx_srt_batch_items_batch_status ON srt_batch_items(batch_id, status);
        CREATE INDEX IF NOT EXISTS idx_srt_batches_user_status ON srt_batches(user_id, status);
        CREATE INDEX IF NOT EXISTS idx_voice_profiles_project_updated ON voice_profiles(project_id, updated_at DESC);
    """)
    conn.commit()

    _recover_orphaned_jobs(conn)


def _migrate_script_status(conn: sqlite3.Connection) -> None:
    """迁移：为 script_projects 添加审核状态相关字段。"""
    table_exists = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='script_projects'"
    ).fetchone()
    if not table_exists:
        return

    cursor = conn.execute("PRAGMA table_info(script_projects)")
    columns = [row[1] for row in cursor.fetchall()]

    if 'status' not in columns:
        conn.execute("ALTER TABLE script_projects ADD COLUMN status TEXT NOT NULL DEFAULT 'pending'")
        logger.info("Added 'status' column to script_projects")

    if 'reviewed_by' not in columns:
        conn.execute("ALTER TABLE script_projects ADD COLUMN reviewed_by TEXT DEFAULT ''")
        logger.info("Added 'reviewed_by' column to script_projects")

    if 'reviewed_at' not in columns:
        conn.execute("ALTER TABLE script_projects ADD COLUMN reviewed_at REAL DEFAULT 0")
        logger.info("Added 'reviewed_at' column to script_projects")

    if 'display_mode' not in columns:
        conn.execute("ALTER TABLE script_projects ADD COLUMN display_mode TEXT NOT NULL DEFAULT 'portrait'")
        logger.info("Added 'display_mode' column to script_projects")

    if 'character_genders' not in columns:
        conn.execute("ALTER TABLE script_projects ADD COLUMN character_genders TEXT DEFAULT '{}'")
        logger.info("Added 'character_genders' column to script_projects")

    # 将管理员上传的剧本设置为已审核状态
    conn.execute("UPDATE script_projects SET status = 'approved' WHERE status = 'pending' AND created_by = 'admin'")
    conn.commit()


def _migrate_job_columns(conn: sqlite3.Connection) -> None:
    """迁移：为 jobs 添加原始参数与人工确认相关字段。"""
    cursor = conn.execute("PRAGMA table_info(jobs)")
    job_columns = [row[1] for row in cursor.fetchall()]

    if 'original_params' not in job_columns:
        conn.execute("ALTER TABLE jobs ADD COLUMN original_params TEXT")
        logger.info("Added 'original_params' column to jobs")

    if 'needs_confirmation' not in job_columns:
        conn.execute("ALTER TABLE jobs ADD COLUMN needs_confirmation INTEGER DEFAULT 0")
        logger.info("Added 'needs_confirmation' column to jobs")

    if 'confirmation_type' not in job_columns:
        conn.execute("ALTER TABLE jobs ADD COLUMN confirmation_type TEXT")
        logger.info("Added 'confirmation_type' column to jobs")

    if 'confirmation_data' not in job_columns:
        conn.execute("ALTER TABLE jobs ADD COLUMN confirmation_data TEXT")
        logger.info("Added 'confirmation_data' column to jobs")
    conn.commit()


def _migrate_script_content_hash(conn: sqlite3.Connection) -> None:
    """Backfill script hashes and merge historical exact duplicates safely."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(script_projects)").fetchall()}
    if "content_hash" not in columns:
        conn.execute("ALTER TABLE script_projects ADD COLUMN content_hash TEXT NOT NULL DEFAULT ''")

    projects = conn.execute(
        "SELECT id FROM script_projects WHERE content_hash IS NULL OR content_hash = ''"
    ).fetchall()
    for project in projects:
        episodes = conn.execute(
            "SELECT episode_no, title, content FROM script_episodes "
            "WHERE project_id = ? ORDER BY episode_no",
            (project["id"],),
        ).fetchall()
        content_hash = script_content_hash([
            {"index": row["episode_no"], "title": row["title"], "content": row["content"]}
            for row in episodes
        ])
        if content_hash:
            conn.execute(
                "UPDATE script_projects SET content_hash = ? WHERE id = ?",
                (content_hash, project["id"]),
            )

    duplicate_hashes = conn.execute(
        "SELECT content_hash FROM script_projects "
        "WHERE content_hash <> '' GROUP BY content_hash HAVING COUNT(*) > 1"
    ).fetchall()
    for duplicate in duplicate_hashes:
        rows = conn.execute(
            "SELECT id FROM script_projects WHERE content_hash = ? "
            "ORDER BY created_at, id",
            (duplicate["content_hash"],),
        ).fetchall()
        keeper_id = int(rows[0]["id"])
        keeper_episodes = {
            int(row["episode_no"]): int(row["id"])
            for row in conn.execute(
                "SELECT id, episode_no FROM script_episodes WHERE project_id = ?",
                (keeper_id,),
            ).fetchall()
        }
        for row in rows[1:]:
            duplicate_id = int(row["id"])
            duplicate_episodes = {
                int(item["episode_no"]): int(item["id"])
                for item in conn.execute(
                    "SELECT id, episode_no FROM script_episodes WHERE project_id = ?",
                    (duplicate_id,),
                ).fetchall()
            }
            if set(keeper_episodes) != set(duplicate_episodes):
                raise RuntimeError(
                    f"Cannot merge script projects {keeper_id} and {duplicate_id}: episode maps differ"
                )
            for episode_no, duplicate_episode_id in duplicate_episodes.items():
                conn.execute(
                    "UPDATE srt_batch_items SET script_episode_id = ? WHERE script_episode_id = ?",
                    (keeper_episodes[episode_no], duplicate_episode_id),
                )
            conn.execute(
                "UPDATE srt_batches SET project_id = ? WHERE project_id = ?",
                (keeper_id, duplicate_id),
            )
            conn.execute(
                "UPDATE voice_profiles SET project_id = ? WHERE project_id = ?",
                (keeper_id, duplicate_id),
            )
            conn.execute("DELETE FROM script_projects WHERE id = ?", (duplicate_id,))

    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_script_projects_content_hash "
        "ON script_projects(content_hash) WHERE content_hash <> ''"
    )
    conn.commit()


def _migrate_voice_profiles(conn: sqlite3.Connection) -> None:
    """Upgrade private voice rows to project-role-ready records safely.

    Existing profiles remain without a project association. They are deliberately
    not exposed to regular users after the migration, so a historical private
    upload can never become team-wide without an administrator assigning it.
    """
    columns = {row[1] for row in conn.execute("PRAGMA table_info(voice_profiles)").fetchall()}
    if not columns:
        return
    if "project_id" not in columns:
        conn.execute("ALTER TABLE voice_profiles ADD COLUMN project_id INTEGER")
    if "character_name" not in columns:
        conn.execute("ALTER TABLE voice_profiles ADD COLUMN character_name TEXT NOT NULL DEFAULT ''")
    if "created_by" not in columns:
        conn.execute("ALTER TABLE voice_profiles ADD COLUMN created_by TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE voice_profiles SET created_by = user_id WHERE created_by = ''")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_voice_profiles_project_updated ON voice_profiles(project_id, updated_at DESC)")
    conn.commit()


def _recover_orphaned_jobs(conn: sqlite3.Connection) -> None:
    """服务器重启时，将遗留的 running/pending 任务标记为 failed，
    并收尾批量字幕条目，避免批次永久卡死在 'dispatching'/'created'。"""
    now = time.time()
    conn.execute(
        "UPDATE jobs SET status = 'failed', error = '服务器重启，任务中断', updated_at = ? "
        "WHERE status IN ('running', 'pending')",
        (now,),
    )
    # 'dispatching'：认领后尚未创建 job（进程在 set_srt_batch_item_job 前崩溃），
    # 重置回 queued 让 _dispatch_srt_batch 重启后重新认领
    conn.execute(
        "UPDATE srt_batch_items SET status = 'queued', job_id = NULL, error = '', updated_at = ? "
        "WHERE status = 'dispatching'",
        (now,),
    )
    # 'created'：job 已创建但已随重启被标记 failed，条目按失败收尾
    conn.execute(
        "UPDATE srt_batch_items SET status = 'failed', error = '服务器重启，任务中断', updated_at = ? "
        "WHERE status = 'created'",
        (now,),
    )
    # 同步批次汇总：所有条目已终态（无 queued/dispatching/created 残留）的批次收尾
    conn.execute(
        """UPDATE srt_batches SET status = 'completed', updated_at = ?
           WHERE id IN (
               SELECT batch_id FROM srt_batch_items
               GROUP BY batch_id
               HAVING COUNT(*) = SUM(CASE WHEN status IN ('completed', 'failed', 'cancelled') THEN 1 ELSE 0 END)
           )""",
        (now,),
    )
    conn.commit()


# ── 用户操作 ──

# ── 音色档案 ──

def create_voice_profile(profile: dict[str, Any]) -> None:
    conn = _get_conn()
    conn.execute(
        """INSERT INTO voice_profiles
           (id, user_id, project_id, character_name, created_by, name, reference_path, reference_text, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (profile["id"], profile.get("user_id", profile.get("created_by", "")), profile["project_id"],
         profile["character_name"], profile.get("created_by", ""), profile["name"], profile["reference_path"],
         profile.get("reference_text", ""), profile["created_at"], profile["updated_at"]),
    )
    conn.commit()


def list_voice_profiles(project_id: int) -> list[dict[str, Any]]:
    rows = _get_conn().execute(
        "SELECT * FROM voice_profiles WHERE project_id = ? ORDER BY character_name COLLATE NOCASE, updated_at DESC", (project_id,)
    ).fetchall()
    return [dict(row) for row in rows]


def get_voice_profile(profile_id: str) -> dict[str, Any] | None:
    row = _get_conn().execute("SELECT * FROM voice_profiles WHERE id = ?", (profile_id,)).fetchone()
    return dict(row) if row else None


def update_voice_profile(profile_id: str, *, character_name: str, reference_text: str) -> bool:
    conn = _get_conn()
    cur = conn.execute(
        "UPDATE voice_profiles SET character_name = ?, name = ?, reference_text = ?, updated_at = ? WHERE id = ?",
        (character_name, character_name, reference_text, time.time(), profile_id),
    )
    conn.commit()
    return cur.rowcount > 0


def delete_voice_profile(profile_id: str) -> bool:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM voice_profiles WHERE id = ?", (profile_id,))
    conn.commit()
    return cur.rowcount > 0

def get_user(username: str) -> dict[str, Any] | None:
    row = _get_conn().execute(
        "SELECT username, password_hash, salt, role, created_at FROM users WHERE username = ?", (username,)
    ).fetchone()
    return dict(row) if row else None


def create_user(username: str, password_hash: str, salt: str, role: str = "user") -> dict[str, Any] | None:
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO users (username, password_hash, salt, role, created_at) VALUES (?, ?, ?, ?, ?)",
            (username, password_hash, salt, role, time.time()),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        return None
    return {"username": username, "role": role, "created_at": time.time()}


def update_user_password(username: str, password_hash: str, salt: str) -> bool:
    conn = _get_conn()
    cur = conn.execute(
        "UPDATE users SET password_hash = ?, salt = ? WHERE username = ?",
        (password_hash, salt, username),
    )
    conn.commit()
    return cur.rowcount > 0


def delete_user(username: str) -> bool:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM users WHERE username = ? AND role != 'admin'", (username,))
    conn.commit()
    return cur.rowcount > 0


def list_users() -> list[dict[str, Any]]:
    rows = _get_conn().execute(
        "SELECT username, role, created_at FROM users ORDER BY created_at"
    ).fetchall()
    return [dict(r) for r in rows]


# ── 浏览器会话 ──

def create_browser_session(
    *,
    session_id: str,
    username: str,
    ip_address: str,
    browser: str,
    platform: str,
    user_agent: str,
    now: float | None = None,
) -> dict[str, Any]:
    now = time.time() if now is None else now
    session = {
        "id": session_id,
        "username": username,
        "ip_address": ip_address,
        "browser": browser,
        "platform": platform,
        "user_agent": user_agent,
        "login_at": now,
        "last_seen_at": now,
        "logout_at": None,
        "status": "online",
    }
    _get_conn().execute(
        """INSERT INTO browser_sessions
           (id, username, ip_address, browser, platform, user_agent, login_at, last_seen_at, logout_at, status)
           VALUES (:id, :username, :ip_address, :browser, :platform, :user_agent, :login_at, :last_seen_at, :logout_at, :status)""",
        session,
    )
    _get_conn().commit()
    return session


def get_browser_session(session_id: str) -> dict[str, Any] | None:
    row = _get_conn().execute("SELECT * FROM browser_sessions WHERE id = ?", (session_id,)).fetchone()
    return dict(row) if row else None


def touch_browser_session(session_id: str, *, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    cur = _get_conn().execute(
        "UPDATE browser_sessions SET last_seen_at = ? WHERE id = ? AND status = 'online'",
        (now, session_id),
    )
    _get_conn().commit()
    return cur.rowcount > 0


def close_browser_session(session_id: str, *, status: str = "offline", now: float | None = None) -> bool:
    if status not in {"offline", "expired"}:
        raise ValueError("invalid browser session status")
    now = time.time() if now is None else now
    cur = _get_conn().execute(
        """UPDATE browser_sessions SET status = ?, logout_at = COALESCE(logout_at, ?)
           WHERE id = ? AND status = 'online'""",
        (status, now, session_id),
    )
    _get_conn().commit()
    return cur.rowcount > 0


def expire_browser_sessions(*, now: float | None = None, offline_after_seconds: float = 90) -> int:
    now = time.time() if now is None else now
    cur = _get_conn().execute(
        """UPDATE browser_sessions SET status = 'offline', logout_at = ?
           WHERE status = 'online' AND last_seen_at < ?""",
        (now, now - offline_after_seconds),
    )
    _get_conn().commit()
    return cur.rowcount


def delete_expired_browser_sessions(*, now: float | None = None, retention_seconds: float = 30 * 86400) -> int:
    now = time.time() if now is None else now
    cur = _get_conn().execute(
        """DELETE FROM browser_sessions
           WHERE status != 'online' AND COALESCE(logout_at, last_seen_at) < ?""",
        (now - retention_seconds,),
    )
    _get_conn().commit()
    return cur.rowcount


def get_browser_sessions(
    *,
    status: str = "all",
    username: str = "",
    query: str = "",
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if status not in {"all", "online", "offline", "expired"}:
        raise ValueError("invalid browser session status")
    page = max(1, page)
    page_size = max(1, min(page_size, 100))
    expire_browser_sessions()

    clauses: list[str] = []
    params: list[Any] = []
    if status != "all":
        clauses.append("status = ?")
        params.append(status)
    if username.strip():
        clauses.append("username = ?")
        params.append(username.strip())
    if query.strip():
        pattern = f"%{query.strip()}%"
        clauses.append("(ip_address LIKE ? OR browser LIKE ? OR platform LIKE ?)")
        params.extend([pattern, pattern, pattern])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    conn = _get_conn()
    total = int(conn.execute(f"SELECT COUNT(*) FROM browser_sessions{where}", params).fetchone()[0])
    rows = conn.execute(
        f"""SELECT id, username, ip_address, browser, platform, login_at, last_seen_at, logout_at, status
            FROM browser_sessions{where}
            ORDER BY last_seen_at DESC LIMIT ? OFFSET ?""",
        [*params, page_size, (page - 1) * page_size],
    ).fetchall()
    summary = conn.execute(
        """SELECT COUNT(*) AS session_count,
                  SUM(CASE WHEN status = 'online' THEN 1 ELSE 0 END) AS online_count,
                  COUNT(DISTINCT CASE WHEN status = 'online' THEN username END) AS users_online,
                  MAX(last_seen_at) AS last_updated_at
           FROM browser_sessions"""
    ).fetchone()
    return {
        "summary": {
            "session_count": int(summary["session_count"] or 0),
            "online_count": int(summary["online_count"] or 0),
            "users_online": int(summary["users_online"] or 0),
            "last_updated_at": summary["last_updated_at"],
        },
        "sessions": [dict(row) for row in rows],
        "pagination": {"page": page, "page_size": page_size, "total": total},
    }


def user_count() -> int:
    row = _get_conn().execute("SELECT COUNT(*) FROM users").fetchone()
    return row[0]


# ── 任务操作 ──

def insert_job(job: dict[str, Any]) -> None:
    conn = _get_conn()
    conn.execute(
        """INSERT INTO jobs (id, name, status, created_at, updated_at, steps, result, error, device, client_ip, user_id, original_params)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            job["id"], job["name"], job["status"],
            job["created_at"], job["updated_at"],
            _json_dumps(job["steps"]),
            _json_dumps(job["result"]) if job.get("result") else None,
            job.get("error"), job.get("device", ""), job.get("client_ip", ""), job.get("user_id", ""),
            _json_dumps(job.get("original_params")) if job.get("original_params") else None,
        ),
    )
    conn.commit()


_JOB_COLUMNS = {"name", "status", "updated_at", "steps", "result", "error", "device", "client_ip", "user_id", "original_params", "needs_confirmation", "confirmation_type", "confirmation_data"}


def update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    conn = _get_conn()
    sets = []
    vals = []
    for k, v in fields.items():
        if k not in _JOB_COLUMNS:
            continue  # 忽略非法列名，防止注入
        if k == "steps":
            sets.append("steps = ?")
            vals.append(_json_dumps(v))
        elif k == "result":
            sets.append("result = ?")
            vals.append(_json_dumps(v) if v else None)
        elif k == "original_params":
            sets.append("original_params = ?")
            vals.append(_json_dumps(v) if v else None)
        elif k == "confirmation_data":
            sets.append("confirmation_data = ?")
            vals.append(_json_dumps(v) if v else None)
        else:
            sets.append(f"{k} = ?")
            vals.append(v)
    if not sets:
        return
    vals.append(job_id)
    conn.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id = ?", vals)
    conn.commit()


def get_job(job_id: str) -> dict[str, Any] | None:
    row = _get_conn().execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        return None
    return _row_to_job(row)


def latest_job_updated_at() -> float:
    row = _get_conn().execute("SELECT MAX(updated_at) FROM jobs").fetchone()
    return float(row[0]) if row and row[0] is not None else 0.0


def list_jobs(user_id: str | None = None, status: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    sql = "SELECT * FROM jobs WHERE 1=1"
    params: list[Any] = []
    if user_id:
        sql += " AND user_id = ?"
        params.append(user_id)
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY updated_at DESC, created_at DESC, rowid DESC LIMIT ?"
    params.append(limit)
    rows = _get_conn().execute(sql, params).fetchall()
    return [_row_to_job(r) for r in rows]


def delete_job(job_id: str) -> bool:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    conn.commit()
    return cur.rowcount > 0


def delete_jobs_by_user(user_id: str, statuses: list[str] | None = None) -> int:
    conn = _get_conn()
    if statuses:
        placeholders = ",".join("?" for _ in statuses)
        cur = conn.execute(
            f"DELETE FROM jobs WHERE user_id = ? AND status IN ({placeholders})",
            [user_id, *statuses],
        )
    else:
        cur = conn.execute("DELETE FROM jobs WHERE user_id = ?", (user_id,))
    conn.commit()
    return cur.rowcount


def cleanup_old_jobs(keep: int = 500) -> int:
    """只保留每个用户最近 keep 条任务。"""
    conn = _get_conn()
    cur = conn.execute(
        """DELETE FROM jobs WHERE id NOT IN (
               SELECT id FROM jobs ORDER BY updated_at DESC LIMIT ?
           )""",
        (keep,),
    )
    conn.commit()
    return cur.rowcount


def get_device_stats() -> list[dict[str, Any]]:
    rows = _get_conn().execute("""
        SELECT
            COALESCE(NULLIF(user_id, ''), '') AS user_id,
            COALESCE(NULLIF(device, ''), '未知设备') AS device,
            client_ip,
            COUNT(*) AS total,
            SUM(CASE WHEN status = 'running' THEN 1 ELSE 0 END) AS running,
            SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed,
            SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed
        FROM jobs
        GROUP BY user_id, device, client_ip
        ORDER BY user_id, total DESC
    """).fetchall()
    return [dict(r) for r in rows]


# ── 剧本库 ──

def create_script_project(
    *,
    title: str,
    source_name: str,
    episodes: list[dict[str, Any]],
    created_by: str = "",
    display_mode: str = "portrait",
    content_hash: str = "",
) -> dict[str, Any]:
    if display_mode not in {"portrait", "landscape"}:
        raise ValueError("display_mode must be portrait or landscape")
    conn = _get_conn()
    now = time.time()
    total_chars = sum(int(ep.get("char_count") or len(ep.get("content", ""))) for ep in episodes)
    content_hash = content_hash or script_content_hash(episodes)
    cur = conn.execute(
        """INSERT INTO script_projects
           (title, source_name, episode_count, total_chars, created_by, display_mode, content_hash, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (title, source_name, len(episodes), total_chars, created_by, display_mode, content_hash, now, now),
    )
    project_id = int(cur.lastrowid)
    for ep in episodes:
        conn.execute(
            """INSERT INTO script_episodes
               (project_id, episode_no, title, filename, content, line_count, char_count, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                project_id,
                int(ep["index"]),
                str(ep["title"]),
                str(ep["filename"]),
                str(ep["content"]),
                int(ep.get("line_count", 0)),
                int(ep.get("char_count", len(str(ep["content"])))),
                now,
            ),
        )
    conn.commit()
    return get_script_project(project_id) or {"id": project_id, "title": title}


def list_script_projects(limit: int = 200, status: str | None = None, created_by: str | None = None) -> list[dict[str, Any]]:
    """获取剧本项目列表。

    Args:
        limit: 返回数量限制
        status: 筛选状态 (pending, approved, rejected)
        created_by: 筛选创建者
    """
    sql = """SELECT id, title, source_name, episode_count, total_chars, created_by, display_mode, character_genders, created_at, updated_at, status, reviewed_by, reviewed_at
             FROM script_projects WHERE 1=1"""
    params: list[Any] = []

    if status:
        sql += " AND status = ?"
        params.append(status)

    if created_by:
        sql += " AND created_by = ?"
        params.append(created_by)

    sql += " ORDER BY updated_at DESC LIMIT ?"
    params.append(limit)

    rows = _get_conn().execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def list_script_projects_for_user(user_id: str, is_admin: bool = False) -> list[dict[str, Any]]:
    """获取用户可见的剧本列表。

    - 管理员：看到所有剧本
    - 普通用户：看到自己上传的 + 已审核的剧本
    """
    if is_admin:
        return list_script_projects()

    conn = _get_conn()
    rows = conn.execute(
        """SELECT id, title, source_name, episode_count, total_chars, created_by, display_mode, character_genders, created_at, updated_at, status, reviewed_by, reviewed_at
           FROM script_projects
           WHERE status = 'approved' OR created_by = ?
           ORDER BY updated_at DESC""",
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def get_script_project(project_id: int) -> dict[str, Any] | None:
    row = _get_conn().execute(
        """SELECT id, title, source_name, episode_count, total_chars, created_by, display_mode, character_genders, created_at, updated_at, status, reviewed_by, reviewed_at
           FROM script_projects WHERE id = ?""",
        (project_id,),
    ).fetchone()
    return dict(row) if row else None


def get_script_project_by_content_hash(content_hash: str) -> dict[str, Any] | None:
    if not content_hash:
        return None
    row = _get_conn().execute(
        """SELECT id, title, source_name, episode_count, total_chars, created_by, display_mode,
                  character_genders, created_at, updated_at, status, reviewed_by, reviewed_at
           FROM script_projects WHERE content_hash = ?""",
        (content_hash,),
    ).fetchone()
    return dict(row) if row else None


# ── 批量 SRT 任务 ──

_SRT_BATCH_TERMINAL_ITEM_STATUSES = {"completed", "failed", "cancelled"}


def create_srt_batch(
    user_id: str, project_id: int, items: list[dict[str, Any]]
) -> dict[str, Any]:
    if not items:
        raise ValueError("srt batch requires at least one item")
    now = time.time()
    batch_id = uuid.uuid4().hex
    conn = _get_conn()
    conn.execute(
        """INSERT INTO srt_batches
           (id, user_id, project_id, status, total_count, valid_count, created_at, updated_at)
           VALUES (?, ?, ?, 'queued', ?, ?, ?, ?)""",
        (batch_id, user_id, project_id, len(items), len(items), now, now),
    )
    for item in items:
        conn.execute(
            """INSERT INTO srt_batch_items
               (batch_id, filename, episode_no, script_episode_id, srt_text, max_chars, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?)""",
            (
                batch_id,
                str(item["filename"]),
                int(item["episode_no"]),
                int(item["script_episode_id"]),
                str(item["srt_text"]),
                int(item["max_chars"]),
                now,
                now,
            ),
        )
    conn.commit()
    return get_srt_batch(batch_id) or {"id": batch_id}


def get_srt_batch(batch_id: str) -> dict[str, Any] | None:
    row = _get_conn().execute(
        """SELECT id, user_id, project_id, status, total_count, valid_count,
                  completed_count, failed_count, created_at, updated_at
           FROM srt_batches WHERE id = ?""",
        (batch_id,),
    ).fetchone()
    return dict(row) if row else None


def list_srt_batch_items(batch_id: str) -> list[dict[str, Any]]:
    rows = _get_conn().execute(
        """SELECT i.id, i.batch_id, i.filename, i.episode_no, i.script_episode_id,
                  i.max_chars, i.status, i.job_id, i.error, i.created_at, i.updated_at,
                  e.title AS script_episode_title
           FROM srt_batch_items i
           JOIN script_episodes e ON e.id = i.script_episode_id
           WHERE i.batch_id = ? ORDER BY i.episode_no, i.id""",
        (batch_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_nonterminal_srt_batches() -> list[dict[str, Any]]:
    rows = _get_conn().execute(
        """SELECT id, user_id, project_id, status, total_count, valid_count,
                  completed_count, failed_count, created_at, updated_at
           FROM srt_batches WHERE status IN ('queued', 'running') ORDER BY created_at"""
    ).fetchall()
    return [dict(row) for row in rows]


def claim_next_srt_batch_items(
    user_id: str, limit: int, batch_id: str | None = None,
) -> list[dict[str, Any]]:
    if limit <= 0:
        return []
    conn = _get_conn()
    clauses = ["b.user_id = ?", "b.status IN ('queued', 'running')", "i.status = 'queued'"]
    params: list[Any] = [user_id]
    if batch_id:
        clauses.append("i.batch_id = ?")
        params.append(batch_id)
    where = " AND ".join(clauses)
    conn.execute("BEGIN IMMEDIATE")
    try:
        rows = conn.execute(
            f"""SELECT i.id FROM srt_batch_items i JOIN srt_batches b ON b.id = i.batch_id
                WHERE {where} ORDER BY i.created_at, i.id LIMIT ?""",
            [*params, limit],
        ).fetchall()
        item_ids = [int(row["id"]) for row in rows]
        if not item_ids:
            conn.commit()
            return []
        placeholders = ",".join("?" for _ in item_ids)
        now = time.time()
        conn.execute(
            f"UPDATE srt_batch_items SET status = 'dispatching', updated_at = ? WHERE id IN ({placeholders})",
            [now, *item_ids],
        )
        conn.execute(
            f"UPDATE srt_batches SET status = 'running', updated_at = ? WHERE id IN (SELECT batch_id FROM srt_batch_items WHERE id IN ({placeholders}))",
            [now, *item_ids],
        )
        claimed = conn.execute(
            f"""SELECT i.*, b.user_id, b.project_id, e.content AS script_text
                FROM srt_batch_items i
                JOIN srt_batches b ON b.id = i.batch_id
                JOIN script_episodes e ON e.id = i.script_episode_id
                WHERE i.id IN ({placeholders}) ORDER BY i.id""",
            item_ids,
        ).fetchall()
        conn.commit()
        return [dict(row) for row in claimed]
    except Exception:
        conn.rollback()
        raise


def set_srt_batch_item_job(item_id: int, job_id: str) -> None:
    now = time.time()
    conn = _get_conn()
    conn.execute(
        "UPDATE srt_batch_items SET job_id = ?, status = 'created', updated_at = ? WHERE id = ?",
        (job_id, now, item_id),
    )
    conn.commit()


def finish_srt_batch_item_for_job(
    job_id: str, status: str, error: str = "",
) -> dict[str, Any] | None:
    if status not in _SRT_BATCH_TERMINAL_ITEM_STATUSES:
        raise ValueError("invalid terminal srt batch item status")
    conn = _get_conn()
    row = conn.execute(
        "SELECT id, batch_id FROM srt_batch_items WHERE job_id = ?", (job_id,)
    ).fetchone()
    if row is None:
        return None
    now = time.time()
    conn.execute(
        "UPDATE srt_batch_items SET status = ?, error = ?, updated_at = ? WHERE id = ?",
        (status, error, now, row["id"]),
    )
    counts = conn.execute(
        """SELECT
               SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_count,
               SUM(CASE WHEN status IN ('failed', 'cancelled') THEN 1 ELSE 0 END) AS failed_count,
               SUM(CASE WHEN status NOT IN ('completed', 'failed', 'cancelled') THEN 1 ELSE 0 END) AS active_count
           FROM srt_batch_items WHERE batch_id = ?""",
        (row["batch_id"],),
    ).fetchone()
    batch_status = "completed" if int(counts["active_count"] or 0) == 0 else "running"
    conn.execute(
        """UPDATE srt_batches SET status = ?, completed_count = ?, failed_count = ?, updated_at = ?
           WHERE id = ?""",
        (batch_status, int(counts["completed_count"] or 0), int(counts["failed_count"] or 0), now, row["batch_id"]),
    )
    conn.commit()
    return get_srt_batch(str(row["batch_id"]))


def fail_srt_batch_item(item_id: int, error: str) -> dict[str, Any] | None:
    row = _get_conn().execute(
        "SELECT batch_id FROM srt_batch_items WHERE id = ?", (item_id,)
    ).fetchone()
    if row is None:
        return None
    now = time.time()
    conn = _get_conn()
    conn.execute(
        "UPDATE srt_batch_items SET status = 'failed', error = ?, updated_at = ? WHERE id = ?",
        (error, now, item_id),
    )
    counts = conn.execute(
        """SELECT SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_count,
                  SUM(CASE WHEN status IN ('failed', 'cancelled') THEN 1 ELSE 0 END) AS failed_count,
                  SUM(CASE WHEN status NOT IN ('completed', 'failed', 'cancelled') THEN 1 ELSE 0 END) AS active_count
           FROM srt_batch_items WHERE batch_id = ?""",
        (row["batch_id"],),
    ).fetchone()
    status = "completed" if int(counts["active_count"] or 0) == 0 else "running"
    conn.execute(
        "UPDATE srt_batches SET status = ?, completed_count = ?, failed_count = ?, updated_at = ? WHERE id = ?",
        (status, int(counts["completed_count"] or 0), int(counts["failed_count"] or 0), now, row["batch_id"]),
    )
    conn.commit()
    return get_srt_batch(str(row["batch_id"]))


def list_script_episodes(project_id: int) -> list[dict[str, Any]]:
    rows = _get_conn().execute(
        """SELECT id, project_id, episode_no, title, filename, line_count, char_count, created_at
           FROM script_episodes
           WHERE project_id = ?
           ORDER BY episode_no""",
        (project_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def get_script_episode(episode_id: int) -> dict[str, Any] | None:
    row = _get_conn().execute(
        """SELECT id, project_id, episode_no, title, filename, content, line_count, char_count, created_at
           FROM script_episodes WHERE id = ?""",
        (episode_id,),
    ).fetchone()
    return dict(row) if row else None


def delete_script_project(project_id: int) -> bool:
    conn = _get_conn()
    cur = conn.execute("DELETE FROM script_projects WHERE id = ?", (project_id,))
    conn.commit()
    return cur.rowcount > 0


def review_script_project(project_id: int, status: str, reviewed_by: str) -> bool:
    """审核剧本项目。

    Args:
        project_id: 剧本ID
        status: 审核状态 (approved, rejected)
        reviewed_by: 审核人
    """
    import time
    conn = _get_conn()
    cur = conn.execute(
        """UPDATE script_projects
           SET status = ?, reviewed_by = ?, reviewed_at = ?, updated_at = ?
           WHERE id = ?""",
        (status, reviewed_by, time.time(), time.time(), project_id),
    )
    conn.commit()
    return cur.rowcount > 0


def update_script_project_display_mode(project_id: int, display_mode: str) -> bool:
    """更新剧本项目的显示模式。

    Args:
        project_id: 剧本ID
        display_mode: 显示模式 (portrait, landscape)
    """
    if display_mode not in {"portrait", "landscape"}:
        raise ValueError("display_mode must be portrait or landscape")
    import time
    conn = _get_conn()
    cur = conn.execute(
        """UPDATE script_projects
           SET display_mode = ?, updated_at = ?
           WHERE id = ?""",
        (display_mode, time.time(), project_id),
    )
    conn.commit()
    return cur.rowcount > 0


def get_pending_scripts_count() -> int:
    """获取待审核剧本数量。"""
    row = _get_conn().execute(
        "SELECT COUNT(*) FROM script_projects WHERE status = 'pending'"
    ).fetchone()
    return row[0] if row else 0


def _row_to_job(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["steps"] = json.loads(d["steps"]) if d.get("steps") else []
    d["result"] = json.loads(d["result"]) if d.get("result") else None
    d["original_params"] = json.loads(d["original_params"]) if d.get("original_params") else None
    return d


# ── 迁移：从旧 JSON 文件导入 ──

def migrate_from_json() -> None:
    """如果旧 JSON 文件存在且数据库为空，自动迁移。"""
    conn = _get_conn()

    # 迁移 users.json
    users_path = DB_PATH.parent / "users.json"
    if users_path.exists() and user_count() == 0:
        try:
            data = json.loads(users_path.read_text(encoding="utf-8"))
            for u in data.get("users", {}).values():
                conn.execute(
                    "INSERT OR IGNORE INTO users (username, password_hash, salt, role, created_at) VALUES (?, ?, ?, ?, ?)",
                    (u["username"], u["password_hash"], u["salt"], u.get("role", "user"), u.get("created_at", 0)),
                )
            conn.commit()
            users_path.rename(users_path.with_suffix(".json.bak"))
        except Exception:
            pass

    # 迁移 job_history.json
    jobs_path = DB_PATH.parent / "job_history.json"
    existing = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    if jobs_path.exists() and existing == 0:
        try:
            data = json.loads(jobs_path.read_text(encoding="utf-8"))
            for item in data:
                conn.execute(
                    """INSERT OR IGNORE INTO jobs (id, name, status, created_at, updated_at, steps, result, error, device, client_ip, user_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        item["job_id"], item.get("name", ""), item["status"],
                        item.get("created_at", 0), item.get("updated_at", 0),
                        json.dumps(item.get("steps", []), ensure_ascii=False),
                        json.dumps(item.get("result"), ensure_ascii=False) if item.get("result") else None,
                        item.get("error"), item.get("device", ""), item.get("client_ip", ""),
                        item.get("user_id", ""),
                    ),
                )
            conn.commit()
            jobs_path.rename(jobs_path.with_suffix(".json.bak"))
        except Exception:
            pass
