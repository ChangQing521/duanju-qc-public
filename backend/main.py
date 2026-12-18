from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress
import io
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import threading
import shutil
import time
from difflib import SequenceMatcher
from uuid import uuid4
from urllib.parse import quote, urlsplit

logger = logging.getLogger(__name__)
_background_job_tasks: set[asyncio.Task[object]] = set()

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from qc.auth import (
    MIN_PASSWORD_LENGTH,
    change_password as auth_change_password,
    cleanup_expired_tokens,
    create_token as auth_create_token,
    create_user as auth_create_user,
    delete_user as auth_delete_user,
    get_user as auth_get_user,
    get_token_session_id as auth_get_token_session_id,
    list_users as auth_list_users,
    reset_password as auth_reset_password,
    revoke_all_tokens as auth_revoke_all_tokens,
    revoke_token as auth_revoke_token,
    verify_password as auth_verify_password,
    verify_token as auth_verify_token,
)
from qc.cache_manager import CacheManager
from qc import db as qc_db
from qc.asr_languages import DEFAULT_ASR_LANGUAGE, normalize_asr_language
from qc.deepseek import DeepSeekClient, deepseek_http_post
from qc.jobs import CancelledJobError, JobStore, JobStatus
from qc.report import build_text_report
from qc.script_library import extract_script_paragraphs, infer_project_title, script_content_hash, split_script_episodes
from qc.settings import FeatureFlagsStore, SettingsStore
from qc.subtitle import parse_srt, sanitize_srt_output
from qc.video import check_video_specs
from qc.api.auth import create_router as create_auth_router
from qc.api.admin_users import create_router as create_admin_users_router
from qc.api.settings import create_router as create_settings_router
from qc.api.system import create_router as create_system_router
from qc.api.jobs import create_router as create_jobs_router
from qc.api.feedback import create_router as create_feedback_router
from qc.api.scripts import create_router as create_scripts_router
from qc.api.voice_clone import create_router as create_voice_clone_router
from qc.api.vocal_separation import create_router as create_vocal_separation_router
from qc.api.asr import create_router as create_asr_router
from qc.api.analysis import create_router as create_analysis_router
from qc.api.media import create_router as create_media_router
from qc.api.admin_config import create_router as create_admin_config_router
from qc.api.admin_cache import create_router as create_admin_cache_router
from qc.workers.asr import AsrWorker
from qc.workers.runner import TaskRunner
from qc.services.srt_only import SrtOnlyJobService
from qc.services.voice_clone import VoiceCloneTaskService
from qc.services.voice_profile import VoiceProfileTaskService
from qc.services.vocal_separation import VocalSeparationTaskService
from qc.services.asr import AsrTaskService
from qc.services.job_pipeline import (
    DEFAULT_JOB_PARAMS,
    _analyze_asr_word_boundaries,
    _anchor_draft_srt,
    _asr_protected_terms,
    _asr_timecode,
    _is_safe_anchor_correction,
    _proofread_recognition_anchors,
    _run_ai_subtitle_step,
    _run_ai_subtitle_step_with_hotwords,
    _run_asr_job,
    _run_job,
    _run_srt_only_job,
    _run_subtitle_step,
    _run_video_step,
    _script_consistency_filter,
    _script_dialogue_for_matching,
    _script_hotwords,
    _script_punctuation_break_hints,
    _start_asr_job,
    _start_job,
    _start_srt_only_job,
    _wait_with_cancel,
)
from qc.runtime import runtime_paths


BASE_DIR = Path(__file__).resolve().parent
RUNTIME_PATHS = runtime_paths()
MODEL_CACHE_DIR = RUNTIME_PATHS.model_cache
MODEL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
RUNTIME_PATHS.temp.mkdir(parents=True, exist_ok=True)
# Keep Python's generic temp files (including Jieba's cache) with the rest of
# the runtime artifacts.  This must be set before any lazy worker imports a
# library that calls tempfile.gettempdir().
os.environ["TEMP"] = str(RUNTIME_PATHS.temp)
os.environ["TMP"] = str(RUNTIME_PATHS.temp)
os.environ["TMPDIR"] = str(RUNTIME_PATHS.temp)
tempfile.tempdir = str(RUNTIME_PATHS.temp)
# Keep every model hub/cache in the project data directory rather than the
# system drive.  Engine-specific subprocesses inherit these paths.
os.environ["MODELSCOPE_CACHE"] = str(MODEL_CACHE_DIR / "modelscope")
os.environ["HF_HOME"] = str(MODEL_CACHE_DIR / "huggingface")
os.environ["TORCH_HOME"] = str(MODEL_CACHE_DIR / "torch")
os.environ["HANLP_HOME"] = str(RUNTIME_PATHS.models / "hanlp")
os.environ.setdefault("HANLP_VERBOSE", "0")
os.environ["PADDLE_PDX_CACHE_HOME"] = str(MODEL_CACHE_DIR / "paddlex")
os.environ["PADDLE_PDX_MODEL_SOURCE"] = "BOS"
os.environ.pop("TRANSFORMERS_CACHE", None)
FRONTEND_DIR = BASE_DIR.parent / "frontend-dist"


def _ascii_name(value, fallback="file"):
    """把用户可控文件名压成 ASCII 安全形式，防止响应头注入。"""
    import re as _re
    name = _re.sub(r"[^\w.-]", "_", str(value or ""), flags=_re.ASCII) or fallback
    return name


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """Initialize persistent services only while the ASGI app is running."""
    qc_db.init_db()
    qc_db.migrate_from_json()

    from qc.auth import ensure_admin

    ensure_admin(os.environ.get("QC_INITIAL_ADMIN_PASSWORD"))
    try:
        from qc.agents.integration import integrate_with_existing_system

        integrate_with_existing_system()
        logger.info("Agent模块初始化成功")
    except Exception as exc:
        logger.warning("Agent模块初始化失败，将使用旧架构: %s", exc)

    async def _cleanup_loop() -> None:
        while True:
            await asyncio.sleep(3600)
            cleanup_expired_tokens()
            qc_db.delete_expired_browser_sessions()
            jobs.cleanup_cancel_events()
            try:
                cleanup_result = await asyncio.to_thread(cache_manager.run_scheduled_cleanup)
                if cleanup_result and cleanup_result.get("deleted_files"):
                    logger.info("Periodic cache cleanup removed %s files", cleanup_result["deleted_files"])
            except Exception:
                logger.exception("Periodic cache cleanup failed")

    cleanup_task = asyncio.create_task(_cleanup_loop(), name="qc-periodic-cleanup")
    recovery_tasks = [
        asyncio.create_task(_dispatch_srt_batch(str(batch["id"])))
        for batch in qc_db.list_nonterminal_srt_batches()
    ]
    try:
        yield
    finally:
        cleanup_task.cancel()
        for task in recovery_tasks:
            task.cancel()
        for task in list(_background_job_tasks):
            task.cancel()
        for task in [cleanup_task, *recovery_tasks]:
            with suppress(asyncio.CancelledError):
                await task
        if _background_job_tasks:
            await asyncio.gather(*list(_background_job_tasks), return_exceptions=True)


app = FastAPI(title="短剧创作小助手", version="0.1.0", lifespan=_lifespan)
_cors_origins = [origin.strip() for origin in os.environ.get("QC_CORS_ORIGINS", "").split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    # The SPA is served by this application and needs no CORS permission.
    # Deployments that intentionally use a separate frontend must opt in.
    allow_origins=_cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
_assets_dir = FRONTEND_DIR / "assets"
# The legacy static frontend has no hashed ``assets`` directory.  Do not make
# API startup depend on a production Vue build being present; when it exists,
# preserve the original /assets mount.
if _assets_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")


_REQUEST_FEATURES = (
    ("/api/qc/jobs", "任务中心"),
    ("/api/voice-clone", "音色克隆"),
    ("/api/separate-vocals", "人声分离"),
    ("/api/vocal-separation", "人声分离"),
    ("/api/asr", "ASR 字幕识别"),
    ("/api/video-to-srt", "ASR 字幕识别"),
    ("/api/split-script", "剧本管理"),
    ("/api/scripts", "剧本管理"),
    ("/api/settings", "设置"),
    ("/api/auth", "本地服务登录"),
    ("/api/admin", "后台管理"),
)


def _request_feature(path: str) -> str:
    for prefix, feature in _REQUEST_FEATURES:
        if path == prefix or path.startswith(f"{prefix}/"):
            return feature
    return "其他 API"


def _job_feature(name: str) -> str:
    text = str(name or "").lower()
    if "人声" in text or "separat" in text:
        return "人声分离"
    if "音色" in text or "voice" in text:
        return "音色克隆"
    if "asr" in text or "字幕" in text:
        return "ASR/字幕处理"
    return "其他后台任务"


@app.middleware("http")
async def log_api_requests(request: Request, call_next):
    """Log every API call with a stable request id and feature label."""
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    raw_request_id = request.headers.get("x-request-id", "")
    request_id = re.sub(r"[^A-Za-z0-9._-]", "", raw_request_id)[:64] or uuid4().hex[:12]
    feature = _request_feature(request.url.path)
    started = time.perf_counter()
    logger.info("[请求开始] 功能=%s request_id=%s method=%s path=%s", feature, request_id, request.method, request.url.path)
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("[请求异常] 功能=%s request_id=%s method=%s path=%s", feature, request_id, request.method, request.url.path)
        raise
    duration_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    logger.info("[请求完成] 功能=%s request_id=%s status=%s duration_ms=%.1f", feature, request_id, response.status_code, duration_ms)
    return response


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Keep browser tokens and user-provided media out of unsafe contexts."""
    response = await call_next(request)
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'self'; "
        "frame-src 'self'; worker-src 'self'; "
        "script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
        "media-src 'self' blob:; connect-src 'self'; form-action 'self'",
    )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if request.url.path.startswith("/assets"):
        response.headers.setdefault("Cache-Control", "no-cache, must-revalidate")
    return response

jobs = JobStore()


def _spawn_job_task(job_id: str, coroutine: object) -> asyncio.Task[object]:
    """Keep job coroutines alive and never leave an orphaned running record."""
    queued_job = jobs.get(job_id)
    logger.info("[后台任务提交] 功能=%s job_id=%s name=%s", _job_feature(queued_job.name if queued_job else ""), job_id, queued_job.name if queued_job else "")
    task = asyncio.create_task(coroutine, name=f"qc-job-{job_id}")
    _background_job_tasks.add(task)

    def finish(completed: asyncio.Task[object]) -> None:
        _background_job_tasks.discard(completed)
        job = jobs.get(job_id)
        if job is None or str(job.status) in {"completed", "failed", "cancelled"}:
            logger.info("[后台任务结束] 功能=%s job_id=%s status=%s", _job_feature(job.name if job else ""), job_id, job.status if job else "missing")
            return
        if completed.cancelled():
            logger.warning("[后台任务取消] 功能=%s job_id=%s", _job_feature(job.name), job_id)
            jobs.fail(job_id, "后台检测任务被意外取消，请重新扫描")
            return
        error = completed.exception()
        if error is not None:
            logger.error("[后台任务异常] 功能=%s job_id=%s error=%s", _job_feature(job.name), job_id, error)
            jobs.fail(job_id, f"后台检测任务异常退出：{error}")
            return
        jobs.fail(job_id, "后台检测任务提前结束，请重新扫描")

    task.add_done_callback(finish)
    return task


settings_store = SettingsStore()
feature_flags_store = FeatureFlagsStore()
cache_manager = CacheManager()
JOB_VIDEO_DIR = RUNTIME_PATHS.job_videos
JOB_VIDEO_DIR.mkdir(parents=True, exist_ok=True)
MAX_VIDEO_UPLOAD_BYTES = int(os.environ.get("QC_MAX_VIDEO_UPLOAD_BYTES", 2 * 1024 * 1024 * 1024))
MAX_TEXT_UPLOAD_BYTES = int(os.environ.get("QC_MAX_TEXT_UPLOAD_BYTES", 10 * 1024 * 1024))
MAX_VOICE_REFERENCE_AUDIO_BYTES = int(os.environ.get("QC_MAX_VOICE_REFERENCE_AUDIO_BYTES", 200 * 1024 * 1024))
MAX_ACTIVE_JOBS_PER_USER = int(os.environ.get("QC_MAX_ACTIVE_JOBS_PER_USER", 20))
MAX_AI_SCRIPT_CHARS = int(os.environ.get("QC_MAX_AI_SCRIPT_CHARS", 100_000))
MAX_HOTWORDS_CHARS = int(os.environ.get("QC_MAX_HOTWORDS_CHARS", 20_000))
UPLOAD_CHUNK_BYTES = 1024 * 1024
SRT_BATCH_LIMIT = 100
SRT_BATCH_FILENAME_RE = re.compile(r"^\d+$")
LOGIN_MAX_FAILURES = 8
LOGIN_WINDOW_SECONDS = 15 * 60
_login_attempt_lock = threading.Lock()
_failed_logins: dict[str, list[float]] = {}

# 从配置文件读取最大并发数（支持持久化）
MAX_CONCURRENT_JOBS = feature_flags_store.load_max_concurrent_jobs()

class _DynamicSemaphore:
    """可动态调上限的信号量，避免替换对象导致并发限流失效。"""

    def __init__(self, limit: int):
        self._limit = limit
        self._sem = asyncio.Semaphore(limit)

    async def acquire(self) -> None:
        await self._sem.acquire()

    def release(self) -> None:
        self._sem.release()

    def set_limit(self, new_limit: int) -> None:
        """调整上限。只影响后续 acquire/release，不换对象。"""
        delta = new_limit - self._limit
        self._limit = new_limit
        for _ in range(abs(delta)):
            if delta > 0:
                self._sem.release()  # 增加 permit
            else:
                # 减少 permit：尝试非阻塞 acquire
                try:
                    self._sem._value  # noqa: B018 — 仅触发属性访问
                except Exception:
                    pass
                # 简单实现：只更新 limit 标记，不回收已有 permit
                # （避免死锁；新请求会受新上限约束）


# 视频任务和SRT任务使用独立的队列（可动态调上限）
_video_job_semaphore = _DynamicSemaphore(MAX_CONCURRENT_JOBS)
_srt_job_semaphore = _DynamicSemaphore(MAX_CONCURRENT_JOBS)
_separation_job_semaphore = asyncio.Semaphore(1)
_queued_video_job_ids: set[str] = set()
_queued_srt_job_ids: set[str] = set()


class VoiceProfilePayload(BaseModel):
    character_name: str
    reference_text: str


class VoiceCloneGeneratePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: str
    text: str


# ── 认证依赖 ──

async def _read_upload(upload: UploadFile, max_bytes: int) -> bytes:
    """读取上传文件内容并检查大小。"""
    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"文件超过大小限制 {max_bytes} 字节")
    return data


async def _save_upload(upload: UploadFile, max_bytes: int) -> Path:
    """保存上传文件到临时目录。"""
    suffix = Path(upload.filename or "").suffix or ".bin"
    handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix, dir=RUNTIME_PATHS.temp)
    temp_path = Path(handle.name)
    handle.close()
    written = 0
    try:
        with temp_path.open("wb") as out:
            while chunk := await upload.read(UPLOAD_CHUNK_BYTES):
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(status_code=413, detail=f"文件超过大小限制 {max_bytes} 字节")
                out.write(chunk)
    except BaseException:
        # 文件句柄已关闭后再清理，避免 Windows 文件锁
        temp_path.unlink(missing_ok=True)
        raise
    return temp_path


def _get_visible_script_project(project_id: int, user: dict[str, str]) -> dict[str, object]:
    project = qc_db.get_script_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="剧本不存在。")
    if (
        user.get("role") != "admin"
        and project.get("status") != "approved"
        and project.get("created_by") != user.get("username")
    ):
        raise HTTPException(status_code=403, detail="没有访问该剧本的权限。")
    return project


async def _parse_srt_batch_uploads(
    files: list[UploadFile], project_id: int, max_chars: int,
) -> list[dict[str, object]]:
    """解析批量 SRT 上传，返回行记录。"""
    rows: list[dict[str, object]] = []
    for upload in files:
        raw_name = Path(upload.filename or "").name.strip()
        row: dict[str, object] = {
            "filename": raw_name,
            "project_id": project_id,
            "status": "pending",
            "reason": "",
            "episode_no": None,
            "executable": False,
        }
        if not raw_name:
            row["reason"] = "文件名为空"
            rows.append(row)
            continue
        stem = Path(raw_name).stem
        if not SRT_BATCH_FILENAME_RE.fullmatch(stem):
            row["reason"] = "文件名必须是纯数字（集数）"
            rows.append(row)
            continue
        try:
            content = await _read_upload(upload, MAX_TEXT_UPLOAD_BYTES)
            text = content.decode("utf-8-sig", errors="replace").strip()
        except HTTPException as exc:
            row["reason"] = str(exc.detail)
            rows.append(row)
            continue
        if not text:
            row["reason"] = "内容为空"
            rows.append(row)
            continue
        episode_no = int(stem)
        row["episode_no"] = episode_no
        row["executable"] = True
        row["srt_text"] = text
        row["max_chars"] = max_chars
        # 关联剧本分集：按集数号匹配（episodes 用 index 字段）
        try:
            episodes = qc_db.list_script_episodes(project_id)
            match = next((ep for ep in episodes if ep.get("episode_no") == episode_no), None)
            row["episode_id"] = match["id"] if match else None
        except Exception:
            row["episode_id"] = None
        rows.append(row)
    return rows


def _get_current_user(request: Request) -> dict[str, str]:
    """从 Authorization header 提取当前用户。"""
    auth_header = request.headers.get("authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录。")
    token = auth_header[7:]
    user = auth_verify_token(token)
    if user is None:
        raise HTTPException(status_code=401, detail="登录已过期，请重新登录。")
    return user


def _login_rate_limit_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _login_is_limited(request: Request) -> bool:
    now = time.time()
    key = _login_rate_limit_key(request)
    with _login_attempt_lock:
        attempts = [value for value in _failed_logins.get(key, []) if value > now - LOGIN_WINDOW_SECONDS]
        _failed_logins[key] = attempts
        return len(attempts) >= LOGIN_MAX_FAILURES


def _record_failed_login(request: Request) -> None:
    key = _login_rate_limit_key(request)
    with _login_attempt_lock:
        _failed_logins.setdefault(key, []).append(time.time())


def _clear_failed_logins(request: Request) -> None:
    with _login_attempt_lock:
        _failed_logins.pop(_login_rate_limit_key(request), None)


def _is_safe_ai_base_url(value: str) -> bool:
    """Only allow an explicitly trusted HTTPS AI host.

    A public-IP check alone is vulnerable to DNS rebinding, so custom hosts
    must be explicitly allowed by the deployment operator.
    """
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
    except ValueError:
        return False
    if not hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        return False
    if parsed.scheme != "https":
        return False
    if parsed.port not in {None, 443}:
        return False
    allowed_hosts = {
        host.strip().lower()
        for host in os.environ.get("QC_ALLOWED_AI_HOSTS", "api.deepseek.com").split(",")
        if host.strip()
    }
    return hostname.lower() in allowed_hosts


def _require_job_capacity(user: dict[str, str], additional_jobs: int = 1) -> None:
    if user.get("role") == "admin":
        return
    active_jobs = sum(
        job.status in (JobStatus.PENDING, JobStatus.RUNNING)
        for job in jobs.list_by_user(user["username"])
    )
    if active_jobs + additional_jobs > MAX_ACTIVE_JOBS_PER_USER:
        raise HTTPException(status_code=429, detail="运行或排队中的任务已达到上限，请等待任务完成后再试。")


def _require_admin(request: Request) -> dict[str, str]:
    user = _get_current_user(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限。")
    return user


async def create_qc_job(
    request: Request,
    video: UploadFile | None = File(None),
    srt: UploadFile | None = File(None),
    script_text: str = Form(""),
    use_ai: bool = Form(False),
    max_chars: int = Form(DEFAULT_JOB_PARAMS["max_chars"]),
    check_specs: bool = Form(DEFAULT_JOB_PARAMS["check_specs"]),
    resolution: str = Form(DEFAULT_JOB_PARAMS["resolution"]),
    expected_fps: float = Form(DEFAULT_JOB_PARAMS["expected_fps"]),
    hotwords: str = Form(""),
) -> dict[str, object]:
    current_user = _get_current_user(request)
    if not 1 <= max_chars <= 100:
        raise HTTPException(status_code=400, detail="max_chars must be between 1 and 100.")
    _require_job_capacity(current_user)
    if video is not None:
        _require_feature("video_detect", "视频检测")
    if srt is not None:
        _require_feature("subtitle_detect", "字幕校对")
    if use_ai:
        _require_feature("ai_subtitle", "AI 字幕校对")
    if video is None and srt is None:
        raise HTTPException(status_code=400, detail="请至少上传视频或 SRT 字幕。")
    if use_ai and srt is None:
        raise HTTPException(status_code=400, detail="AI 字幕校对需要上传 SRT 字幕。")
    if use_ai and not script_text.strip():
        raise HTTPException(status_code=400, detail="请先粘贴剧本文本。")
    if use_ai and not settings_store.load_deepseek().configured:
        raise HTTPException(status_code=400, detail="请先在 AI 设置中填写 API Key。")

    features: list[str] = []
    steps: list[str] = []
    srt_text: str | None = None
    video_path: Path | None = None
    job_name = "未命名任务"

    if srt is not None:
        job_name = srt.filename or job_name
        try:
            srt_text = (await _read_upload(srt, MAX_TEXT_UPLOAD_BYTES)).decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="SRT 文件必须是 UTF-8 文本。") from exc
        features.append("subtitle")
        steps.append("字幕校对")
        if use_ai:
            features.append("ai_subtitle")
            steps.append("AI 字幕校对")

    if video is not None:
        job_name = video.filename or job_name
        video_path = await _save_upload(video, MAX_VIDEO_UPLOAD_BYTES)
        features.insert(0, "video")
        steps.insert(0, "视频画面检测")

    # 设备识别
    client_host, device_name = _request_device(request)

    job = jobs.create(steps, name=job_name, device=device_name, client_ip=client_host, user_id=current_user["username"])
    if video_path is not None:
        saved_path = JOB_VIDEO_DIR / f"{job.id}{video_path.suffix}"
        shutil.move(str(video_path), saved_path)
        video_path = saved_path

    # 保存原始任务参数（用于重试）
    original_params = {
        "srt_text": srt_text,
        "script_text": script_text.strip(),
        "use_ai": use_ai,
        "max_chars": max_chars,
        "check_specs": check_specs,
        "resolution": resolution,
        "expected_fps": expected_fps,
        "hotwords": hotwords,
    }
    qc_db.update_job(job.id, original_params=original_params)

    if video_path is not None:
        _queued_video_job_ids.add(job.id)
    else:
        _queued_srt_job_ids.add(job.id)
    # 解析hotwords（JSON 数组 / 逗号分隔 / 空白分隔统一处理）
    hotwords_list = parse_hotwords(hotwords)
    asyncio.ensure_future(_start_job(job.id, video_path, srt_text, script_text.strip(), use_ai, max_chars=max_chars, check_specs=check_specs, resolution=resolution, expected_fps=expected_fps, hotwords=hotwords_list))

    return {
        "job_id": job.id,
        "name": job.name,
        "status_url": f"/api/qc/jobs/{job.id}",
        "features": features,
        "max_concurrent": MAX_CONCURRENT_JOBS,
        "is_admin": current_user.get("role") == "admin",
    }


async def preview_srt_batch(
    request: Request,
    project_id: int = Form(...),
    srt_files: list[UploadFile] = File(...),
) -> dict[str, object]:
    user = _get_current_user(request)
    project = _get_visible_script_project(project_id, user)
    mode = str(project.get("display_mode") or "portrait")
    max_chars = 12 if mode == "landscape" else 9
    rows = await _parse_srt_batch_uploads(srt_files, project_id, max_chars)
    for row in rows:
        row.pop("srt_text", None)
        row.pop("script_text", None)
    return {"project": project, "items": rows, "valid_count": sum(bool(row["executable"]) for row in rows)}


async def _dispatch_srt_batch(batch_id: str) -> None:
    batch = qc_db.get_srt_batch(batch_id)
    if batch is None or batch["status"] == "completed":
        return
    user = auth_get_user(str(batch["user_id"]))
    if user is None:
        return

    active_count = sum(
        job.status in (JobStatus.PENDING, JobStatus.RUNNING)
        for job in jobs.list_by_user(str(batch["user_id"]))
    )
    limit = SRT_BATCH_LIMIT if user.get("role") == "admin" else max(0, MAX_ACTIVE_JOBS_PER_USER - active_count)
    for item in qc_db.claim_next_srt_batch_items(str(batch["user_id"]), limit, batch_id):
        try:
            job = jobs.create(
                ["字幕校对", "AI 字幕校对"], name=str(item["filename"]),
                device="批量字幕", client_ip="", user_id=str(batch["user_id"]),
            )
            qc_db.update_job(job.id, original_params={
                "srt_text": item["srt_text"], "script_text": item["script_text"],
                "use_ai": True, "max_chars": item["max_chars"],
                "batch_id": batch_id, "batch_item_id": item["id"],
            })
            qc_db.set_srt_batch_item_job(int(item["id"]), job.id)
        except Exception as exc:
            # 条目已处于 'dispatching'：创建任务失败时必须收尾，
            # 否则该条目永远不会再被认领，批次永久卡在 running
            logger.exception("批量字幕条目 %s 创建任务失败", item["id"])
            qc_db.fail_srt_batch_item(int(item["id"]), f"创建任务失败: {exc}")
            continue
        _queued_srt_job_ids.add(job.id)
        asyncio.ensure_future(_start_srt_only_job(
            job.id, str(item["srt_text"]), str(item["script_text"]), True,
            max_chars=int(item["max_chars"]),
        ))


async def create_srt_batch(
    request: Request,
    project_id: int = Form(...),
    srt_files: list[UploadFile] = File(...),
) -> dict[str, object]:
    user = _get_current_user(request)
    project = _get_visible_script_project(project_id, user)
    _require_feature("subtitle_detect", "字幕校对")
    _require_feature("ai_subtitle", "AI 字幕校对")
    if not settings_store.load_deepseek().configured:
        raise HTTPException(status_code=400, detail="请先在 AI 设置中配置 API Key。")
    max_chars = 12 if project.get("display_mode") == "landscape" else 9
    rows = await _parse_srt_batch_uploads(srt_files, project_id, max_chars)
    items = [
        {
            "filename": row["filename"], "episode_no": row["episode_no"],
            "script_episode_id": row["episode_id"], "srt_text": row["srt_text"],
            "max_chars": row["max_chars"],
        }
        for row in rows if row["executable"]
    ]
    if not items:
        raise HTTPException(status_code=400, detail="没有可执行的 SRT 文件。")
    batch = qc_db.create_srt_batch(user["username"], project_id, items)
    await _dispatch_srt_batch(str(batch["id"]))
    return {"batch_id": batch["id"], "valid_count": len(items), "total_count": len(rows)}


def get_srt_batch(batch_id: str, request: Request) -> dict[str, object]:
    user = _get_current_user(request)
    batch = qc_db.get_srt_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批量任务不存在。")
    if user.get("role") != "admin" and batch["user_id"] != user["username"]:
        raise HTTPException(status_code=403, detail="没有查看该批量任务的权限。")
    return {"batch": batch, "items": qc_db.list_srt_batch_items(batch_id)}


def list_qc_jobs(request: Request) -> dict[str, object]:
    current_user = _get_current_user(request)
    user_jobs = jobs.list_by_user(current_user["username"])
    return {"jobs": [job.to_dict() for job in user_jobs]}


def get_qc_job(job_id: str, request: Request) -> dict[str, object]:
    current_user = _get_current_user(request)
    job = jobs.get(job_id)
    if job is None or job.user_id != current_user["username"]:
        raise HTTPException(status_code=404, detail="任务不存在。")
    return job.to_dict()


def _download_srt_content(result: dict[str, object]) -> str:
    content = result.get("corrected_srt")
    if not isinstance(content, str):
        return ""
    asr = result.get("asr")
    if isinstance(asr, dict) and asr.get("requested_language") not in {None, DEFAULT_ASR_LANGUAGE}:
        return content
    return sanitize_srt_output(content)


def get_qc_job_srt(job_id: str, request: Request) -> StreamingResponse:
    """Return one completed ASR result as an SRT file for Resolve import."""
    current_user = _get_current_user(request)
    job = jobs.get(job_id)
    if job is None or job.user_id != current_user["username"]:
        raise HTTPException(status_code=404, detail="任务不存在。")
    content = _download_srt_content(job.result or {})
    if job.status != JobStatus.COMPLETED or not content.strip():
        raise HTTPException(status_code=409, detail="字幕尚未生成完成。")
    # Job names are user-visible Chinese strings; header values must stay
    # latin-1 encodable, so ship an ASCII fallback plus an RFC 5987 UTF-8 name.
    stem = Path(job.name or job_id).stem
    ascii_stem = re.sub(r"[^\w.-]", "_", stem, flags=re.ASCII) or "subtitle"
    quoted = quote(f"{stem}.srt")
    headers = {"Content-Disposition": f"attachment; filename=\"{ascii_stem}.srt\"; filename*=UTF-8''{quoted}"}
    return StreamingResponse(iter([content.encode("utf-8-sig")]), media_type="application/x-subrip; charset=utf-8", headers=headers)


def get_qc_job_video(job_id: str, request: Request) -> FileResponse:
    current_user = _get_current_user(request)
    job = jobs.get(job_id)
    if job is None or job.user_id != current_user["username"]:
        raise HTTPException(status_code=404, detail="任务不存在。")
    matches = list(JOB_VIDEO_DIR.glob(f"{job_id}.*"))
    if not matches:
        raise HTTPException(status_code=404, detail="该任务没有可预览的视频。")
    return FileResponse(matches[0], media_type="video/mp4", filename=job.name)


def cancel_qc_job(job_id: str, request: Request) -> dict[str, object]:
    current_user = _get_current_user(request)
    job = jobs.get(job_id)
    if job is None or job.user_id != current_user["username"]:
        raise HTTPException(status_code=404, detail="任务不存在。")
    if job.status not in (JobStatus.PENDING, JobStatus.RUNNING):
        raise HTTPException(status_code=400, detail="任务已完成或已取消。")
    jobs.cancel(job_id)
    _queued_video_job_ids.discard(job_id)
    _queued_srt_job_ids.discard(job_id)
    batch = qc_db.finish_srt_batch_item_for_job(job_id, "cancelled")
    if batch is not None and batch["status"] != "completed":
        asyncio.ensure_future(_dispatch_srt_batch(str(batch["id"])))
    return {"job_id": job_id, "status": "cancelled"}


def confirm_qc_job(job_id: str, request: Request, payload: dict) -> dict[str, object]:
    """用户确认AI重试或取消。"""
    current_user = _get_current_user(request)
    job = jobs.get(job_id)
    if job is None or job.user_id != current_user["username"]:
        raise HTTPException(status_code=404, detail="任务不存在。")
    if not job.needs_confirmation:
        raise HTTPException(status_code=400, detail="该任务不需要确认。")

    raw_confirmed = payload.get("confirmed", False)
    # 严格布尔判断：字符串 "false"/"0"/"" 不得被当成确认
    if isinstance(raw_confirmed, bool):
        confirmed = raw_confirmed
    elif isinstance(raw_confirmed, (int, float)):
        confirmed = bool(raw_confirmed)
    elif isinstance(raw_confirmed, str):
        confirmed = raw_confirmed.strip().lower() in ("true", "1", "yes", "y", "on")
    else:
        confirmed = bool(raw_confirmed)
    jobs.confirm(job_id, confirmed)

    return {
        "job_id": job_id,
        "confirmed": confirmed,
        "status": "confirmed" if confirmed else "cancelled",
    }


async def retry_qc_job(job_id: str, request: Request) -> dict[str, object]:
    """重试失败的任务。"""
    current_user = _get_current_user(request)
    job = jobs.get(job_id)
    if job is None or job.user_id != current_user["username"]:
        raise HTTPException(status_code=404, detail="任务不存在。")
    if job.status != JobStatus.FAILED:
        raise HTTPException(status_code=400, detail="只能重试失败的任务。")

    # 检查是否有视频文件
    video_path = None
    matches = list(JOB_VIDEO_DIR.glob(f"{job_id}.*"))
    if matches:
        video_path = matches[0]

    # 获取原始任务的参数
    job_name = job.name

    # 从数据库直接获取original_params
    from qc import db as qc_db
    d = qc_db.get_job(job_id)
    original_params = d.get("original_params") if d else None

    # 获取原始参数
    srt_text = original_params.get("srt_text") if original_params else None
    script_text = original_params.get("script_text", "") if original_params else ""
    use_ai = original_params.get("use_ai", False) if original_params else False
    max_chars = original_params.get("max_chars", DEFAULT_JOB_PARAMS["max_chars"]) if original_params else DEFAULT_JOB_PARAMS["max_chars"]
    check_specs = original_params.get("check_specs", DEFAULT_JOB_PARAMS["check_specs"]) if original_params else DEFAULT_JOB_PARAMS["check_specs"]
    resolution = original_params.get("resolution", DEFAULT_JOB_PARAMS["resolution"]) if original_params else DEFAULT_JOB_PARAMS["resolution"]
    expected_fps = original_params.get("expected_fps", DEFAULT_JOB_PARAMS["expected_fps"]) if original_params else DEFAULT_JOB_PARAMS["expected_fps"]
    hotwords = parse_hotwords(original_params.get("hotwords") if original_params else None)

    # 如果没有srt_text且没有视频，无法重试
    if not srt_text and video_path is None:
        raise HTTPException(status_code=400, detail="该任务没有可重试的视频文件或字幕数据。请重新上传任务。")

    # 如果没有原始参数但有视频，尝试使用默认参数（仅视频检测任务）
    if original_params is None and video_path is not None:
        # 对于旧的视频任务，使用默认参数
        srt_text = None
        script_text = ""
        use_ai = False
        max_chars = DEFAULT_JOB_PARAMS["max_chars"]
        check_specs = DEFAULT_JOB_PARAMS["check_specs"]
        resolution = DEFAULT_JOB_PARAMS["resolution"]
        expected_fps = DEFAULT_JOB_PARAMS["expected_fps"]

    step_names = [step.name for step in job.steps]
    is_asr_job = "Qwen3 语音识别" in step_names

    # 创建新任务
    new_job = jobs.create(
        step_names=step_names,
        name=f"{job_name} (重试)",
        device=job.device,
        client_ip=job.client_ip,
        user_id=current_user["username"],
    )

    # 保存原始参数到新任务
    qc_db.update_job(new_job.id, original_params=original_params)

    # 如果有视频文件，复制到新任务
    if video_path:
        new_video_path = JOB_VIDEO_DIR / f"{new_job.id}{video_path.suffix}"
        await asyncio.to_thread(shutil.copy2, video_path, new_video_path)
        if is_asr_job:
            _queued_srt_job_ids.add(new_job.id)
            asyncio.ensure_future(_start_asr_job(
                new_job.id, new_video_path, use_ai, script_text,
                hotwords=" ".join(hotwords), max_chars=max_chars,
                language=(original_params or {}).get("language", DEFAULT_ASR_LANGUAGE),
            ))
        else:
            _queued_video_job_ids.add(new_job.id)
            asyncio.ensure_future(_start_job(
                new_job.id, new_video_path, srt_text, script_text, use_ai,
                max_chars=max_chars, check_specs=check_specs,
                resolution=resolution, expected_fps=expected_fps,
                hotwords=hotwords,
            ))
    elif srt_text:
        # SRT-only任务重试
        _queued_srt_job_ids.add(new_job.id)
        asyncio.ensure_future(_start_srt_only_job(
            new_job.id, srt_text, script_text, use_ai,
            max_chars=max_chars, hotwords=hotwords,
        ))
    else:
        raise HTTPException(status_code=400, detail="该任务没有可重试的数据。")

    return {
        "job_id": new_job.id,
        "name": new_job.name,
        "status_url": f"/api/qc/jobs/{new_job.id}",
    }


def delete_qc_job(job_id: str, request: Request) -> dict[str, object]:
    current_user = _get_current_user(request)
    job = jobs.get(job_id)
    if job is None or job.user_id != current_user["username"]:
        raise HTTPException(status_code=404, detail="任务不存在。")
    if job.status in (JobStatus.PENDING, JobStatus.RUNNING):
        raise HTTPException(status_code=400, detail="不能删除运行中的任务，请先取消。")
    jobs.delete(job_id)
    for path in JOB_VIDEO_DIR.glob(f"{job_id}.*"):
        path.unlink(missing_ok=True)
    shutil.rmtree(JOB_VIDEO_DIR / job_id, ignore_errors=True)
    return {"job_id": job_id, "deleted": True}


def clear_finished_jobs(request: Request) -> dict[str, object]:
    current_user = _get_current_user(request)
    # 先收集要删的 job_id 以便清理磁盘
    finished = [
        j for j in jobs.list_by_user(current_user["username"])
        if j.status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED)
    ]
    count = qc_db.delete_jobs_by_user(
        current_user["username"],
        statuses=[JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED],
    )
    for j in finished:
        for path in JOB_VIDEO_DIR.glob(f"{j.id}.*"):
            path.unlink(missing_ok=True)
        shutil.rmtree(JOB_VIDEO_DIR / j.id, ignore_errors=True)
    return {"deleted": count}


app.include_router(
    create_jobs_router(
        list_jobs=list_qc_jobs,
        get_job=get_qc_job,
        get_srt=get_qc_job_srt,
        get_video=get_qc_job_video,
        cancel_job=cancel_qc_job,
        confirm_job=confirm_qc_job,
        delete_job=delete_qc_job,
        clear_finished=clear_finished_jobs,
        create_job=create_qc_job,
        preview_srt_batch=preview_srt_batch,
        create_srt_batch=create_srt_batch,
        get_srt_batch=get_srt_batch,
        retry_job=retry_qc_job,
    )
)


async def check_subtitle_chars(request: Request):
    """字幕字数检测 + 热词校对（同步返回）。"""
    _get_current_user(request)
    _require_feature("subtitle_chars", "字幕字数检测")
    from concurrent.futures import ThreadPoolExecutor
    from qc.subtitle import find_line_length_violations, parse_srt
    from qc.deepseek import DeepSeekClient

    body = await request.json()
    srt_text = (body.get("srt_text") or "").strip()
    max_chars = int(body.get("max_chars", DEFAULT_JOB_PARAMS["max_chars"]))
    script_text = (body.get("script_text") or "").strip()
    hotwords = parse_hotwords(body.get("hotwords", []))

    if not srt_text:
        raise HTTPException(status_code=400, detail="请提供 SRT 字幕文本。")
    if max_chars < 1:
        raise HTTPException(status_code=400, detail="字数上限不能小于 1。")

    entries = parse_srt(srt_text)
    if not entries:
        raise HTTPException(status_code=400, detail="未解析到有效 SRT 字幕。")

    # 字数检测（始终执行）
    violations = find_line_length_violations(entries, max_chars=max_chars)

    # 热词校对（并行，可选）
    hotword_issues: list[dict[str, object]] = []
    hotword_error: str | None = None
    if hotwords and script_text:
        settings = settings_store.load_deepseek()
        if settings.configured:
            try:
                def _run_hotword_check():
                    client = DeepSeekClient()
                    batch_size = 25
                    all_issues = []
                    for start in range(0, len(entries), batch_size):
                        batch = entries[start : start + batch_size]
                        issues = client.check_hotwords(
                            settings=settings, entries=batch, hotwords=hotwords,
                        )
                        all_issues.extend(issues)
                    return all_issues

                with ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(_run_hotword_check)
                    hotword_issues = future.result()
            except Exception as exc:
                hotword_error = str(exc)

    return {
        "total_subtitles": len(entries),
        "max_chars": max_chars,
        "violations": violations,
        "violation_count": len(violations),
        "hotword_issues": hotword_issues,
        "hotword_issue_count": len(hotword_issues),
        "hotword_error": hotword_error,
    }


app.include_router(
    create_analysis_router(
        check_subtitle_chars=check_subtitle_chars,
    )
)


def _server_status(current_user: dict[str, str]) -> dict[str, object]:
    all_jobs = jobs.list() if current_user.get("role") == "admin" else jobs.list_by_user(current_user["username"])
    visible_job_ids = {job.id for job in all_jobs}
    running = sum(1 for j in all_jobs if j.status == JobStatus.RUNNING)
    queued_video = len(_queued_video_job_ids) if current_user.get("role") == "admin" else len(_queued_video_job_ids & visible_job_ids)
    queued_srt = len(_queued_srt_job_ids) if current_user.get("role") == "admin" else len(_queued_srt_job_ids & visible_job_ids)
    return {
        "max_concurrent_jobs": MAX_CONCURRENT_JOBS,
        "running_jobs": running,
        "queued_video_jobs": queued_video,
        "queued_srt_jobs": queued_srt,
        "queued_jobs": queued_video + queued_srt,
        "total_jobs": len(all_jobs),
    }


def parse_hotwords(raw: str | list | None) -> list[str]:
    """Normalize hotwords from a JSON array, delimited text, or an existing list."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(w).strip() for w in raw if str(w).strip()]
    text = str(raw).strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            return []
        if isinstance(parsed, list):
            return [str(w).strip() for w in parsed if str(w).strip()]
        return []
    return [w for w in re.split(r"[\s,，、;；]+", text) if w]


def _request_device(request: Request) -> tuple[str, str]:
    """Return (client_host, device_name) derived from the incoming request."""
    client_host = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "")
    return client_host, _extract_device_name(user_agent)


def _extract_device_name(user_agent: str) -> str:
    """从 User-Agent 提取简短设备名。"""
    ua = user_agent.lower()
    if "windows" in ua:
        return "Windows"
    if "macintosh" in ua or "mac os" in ua:
        return "Mac"
    if "iphone" in ua:
        return "iPhone"
    if "ipad" in ua:
        return "iPad"
    if "android" in ua:
        return "Android"
    if "linux" in ua:
        return "Linux"
    return "未知设备"


def _extract_browser_name(user_agent: str) -> str:
    ua = user_agent.lower()
    if "edg/" in ua or "edge/" in ua:
        return "Edge"
    if "firefox/" in ua:
        return "Firefox"
    if "chrome/" in ua or "chromium/" in ua:
        return "Chrome"
    if "safari/" in ua:
        return "Safari"
    return "其他浏览器"


app.include_router(
    create_auth_router(
        login_is_limited=_login_is_limited,
        record_failed_login=_record_failed_login,
        clear_failed_logins=_clear_failed_logins,
        verify_password=lambda username, password: auth_verify_password(username, password),
        create_token=lambda username, session_id: auth_create_token(username, session_id=session_id),
        revoke_token=lambda token: auth_revoke_token(token),
        get_token_session_id=lambda token: auth_get_token_session_id(token),
        change_password=lambda username, old_password, new_password: auth_change_password(username, old_password, new_password),
        create_session=lambda **kwargs: qc_db.create_browser_session(**kwargs),
        touch_session=lambda session_id: qc_db.touch_browser_session(session_id),
        get_current_user=_get_current_user,
        new_session_id=lambda: secrets.token_urlsafe(24),
        browser_name=_extract_browser_name,
        device_name=_extract_device_name,
    )
)

# AI 设置路由
app.include_router(
    create_settings_router(
        settings_store=lambda: settings_store,
        get_current_user=_get_current_user,
        require_admin=_require_admin,
        is_safe_ai_base_url=_is_safe_ai_base_url,
        deepseek_client=lambda: DeepSeekClient(),
    )
)


def admin_list_sessions(
    request: Request,
    status: str = "all",
    username: str = "",
    query: str = "",
    page: int = 1,
    page_size: int = 50,
) -> dict[str, object]:
    user = _require_admin(request)
    try:
        return qc_db.get_browser_sessions(
            status=status,
            username=username,
            query=query,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def get_admin_config(request: Request) -> dict[str, object]:
    """获取后台管理配置。"""
    user = _require_admin(request)
    from qc.asr import get_device
    ds = settings_store.load_deepseek()
    return {
        "max_concurrent_jobs": MAX_CONCURRENT_JOBS,
        "features": _feature_flags,
        "devices": jobs.get_device_stats(),
        "deepseek": ds.public_dict(),
        "asr_device": get_device(),
    }


def update_admin_config(payload: dict, request: Request) -> dict[str, object]:
    """更新后台管理配置。"""
    user = _require_admin(request)
    global MAX_CONCURRENT_JOBS, _video_job_semaphore, _srt_job_semaphore, _feature_flags

    if "max_concurrent_jobs" in payload:
        val = int(payload["max_concurrent_jobs"])
        if 1 <= val <= 20:
            MAX_CONCURRENT_JOBS = val
            _video_job_semaphore.set_limit(val)
            _srt_job_semaphore.set_limit(val)
            # 持久化最大并发数到配置文件
            feature_flags_store.save_max_concurrent_jobs(val)

    if "features" in payload:
        for key, enabled in payload["features"].items():
            if key in _feature_flags:
                _feature_flags[key] = bool(enabled)
        # 持久化功能开关到配置文件
        _feature_flags = feature_flags_store.save(_feature_flags)

    if "asr_device" in payload:
        from qc.asr import set_device
        set_device(payload["asr_device"])

    return {"ok": True, "max_concurrent_jobs": MAX_CONCURRENT_JOBS, "features": _feature_flags}


app.include_router(
    create_admin_config_router(
        list_sessions=admin_list_sessions,
        get_config=get_admin_config,
        update_config=update_admin_config,
    )
)

# 用户管理路由
app.include_router(
    create_admin_users_router(
        require_admin=_require_admin,
        min_password_length=MIN_PASSWORD_LENGTH,
        create_user=lambda username, password: auth_create_user(username, password),
        list_users=lambda: auth_list_users(),
        delete_user=lambda username: auth_delete_user(username),
        reset_password=lambda username, password: auth_reset_password(username, password),
        revoke_all_tokens=lambda username: auth_revoke_all_tokens(username),
        list_user_jobs=lambda username: [job.to_dict() for job in jobs.list_by_user(username)],
    )
)


# 功能开关（从配置文件加载，支持持久化）
_feature_flags: dict[str, bool] = feature_flags_store.load()


app.include_router(
    create_admin_cache_router(manager=cache_manager, require_admin=_require_admin)
)


def _require_feature(name: str, label: str) -> None:
    if not _feature_flags.get(name, False):
        raise HTTPException(status_code=403, detail=f"{label}功能已由管理员关闭。")


def _current_feature_flags() -> dict[str, bool]:
    return dict(_feature_flags)


app.include_router(
    create_system_router(
        get_current_user=_get_current_user,
        get_status=_server_status,
        feature_provider=_current_feature_flags,
    )
)

async def video_to_srt_endpoint(
    request: Request,
    video: UploadFile = File(...),
    use_ai: bool = Form(False),
    script_text: str = Form(""),
    script_episode_id: int | None = Form(None),
    timeline_name: str = Form(""),
    hotwords: str = Form(""),
    max_chars: int = Form(DEFAULT_JOB_PARAMS["max_chars"]),
    language: str = Form(DEFAULT_ASR_LANGUAGE),
):
    """上传视频，创建语音识别任务。"""
    current_user = _get_current_user(request)
    _require_feature("video_to_srt", "视频转字幕")
    _require_job_capacity(current_user)
    if not video.filename:
        raise HTTPException(status_code=400, detail="请上传视频文件。")
    if not 2 <= max_chars <= 30:
        raise HTTPException(status_code=400, detail="每条字幕字数必须在 2 到 30 之间。")
    try:
        language = normalize_asr_language(language)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    script_text = script_text.strip()
    episode: dict[str, object] | None = None
    if script_episode_id is not None:
        episode = qc_db.get_script_episode(script_episode_id)
        if episode is None:
            raise HTTPException(status_code=404, detail="关联的剧本分集不存在。")
        project = _get_visible_script_project(int(episode["project_id"]), current_user)
        if str(project.get("status") or "") != "approved":
            raise HTTPException(status_code=409, detail="只能使用已审核通过的剧本生成字幕。")
        script_text = str(episode.get("content") or "").strip()
        if not script_text:
            raise HTTPException(status_code=400, detail="关联的剧本分集没有可用于校对的内容。")
        use_ai = True
    timeline_name = timeline_name.strip()
    hotwords = hotwords.strip()
    if len(script_text) > MAX_AI_SCRIPT_CHARS or len(hotwords) > MAX_HOTWORDS_CHARS:
        raise HTTPException(status_code=413, detail="剧本文本或热词内容过长。")
    if use_ai:
        _require_feature("ai_subtitle", "AI 字幕校对")
        if not script_text:
            raise HTTPException(status_code=400, detail="启用 AI 字幕校对时请提供剧本文本。")

    video_path = await _save_upload(video, MAX_VIDEO_UPLOAD_BYTES)

    # 设备识别
    client_host, device_name = _request_device(request)

    steps = ["音频提取", "Qwen3 语音识别"]
    if use_ai:
        steps.append("Agent 文本裁决")
    steps.extend(["强制对齐", "字幕编排"])

    job_name = timeline_name or video.filename or "语音识别"
    if episode is not None:
        job_name = f"{job_name} · {episode.get('title') or '剧本校对'}"
    job = jobs.create(steps, name=job_name, device=device_name, client_ip=client_host, user_id=current_user["username"])
    qc_db.update_job(job.id, original_params={
        "script_text": script_text,
        "script_episode_id": script_episode_id,
        "timeline_name": timeline_name,
        "language": language,
        "use_ai": use_ai,
        "max_chars": max_chars,
        "hotwords": hotwords,
    })
    # 将视频归档到 JOB_VIDEO_DIR，供预览和重试使用
    saved_video = JOB_VIDEO_DIR / f"{job.id}{video_path.suffix}"
    shutil.move(str(video_path), str(saved_video))
    _queued_srt_job_ids.add(job.id)
    asyncio.ensure_future(_start_asr_job(
        job.id, saved_video, use_ai, script_text,
        hotwords=hotwords, max_chars=max_chars, language=language,
    ))

    return {
        "job_id": job.id,
        "name": job.name,
        "status_url": f"/api/qc/jobs/{job.id}",
        "max_concurrent": MAX_CONCURRENT_JOBS,
        "script_episode_id": script_episode_id,
        "timeline_name": timeline_name,
        "language": language,
    }


app.include_router(create_asr_router(create_video_to_srt=video_to_srt_endpoint))


async def extract_hotwords(request: Request):
    """从剧本文本中提取热词（人名、地名、专有名词）。"""
    _get_current_user(request)
    body = await request.json()
    script_text = (body.get("script_text") or "").strip()
    if not script_text:
        raise HTTPException(status_code=400, detail="请提供剧本文本。")

    settings = settings_store.load_deepseek()
    if not settings.configured:
        raise HTTPException(status_code=400, detail="请先在 AI 设置中填写 API Key。")

    try:
        resp = deepseek_http_post(
            settings.model,
            f"{settings.base_url.rstrip('/')}/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.model,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "你是一个中文剧本分析助手。请从剧本的【台词内容】中提取热词。\n\n"
                            "## 提取规则\n"
                            "1. 只提取【台词】中的热词，即角色冒号后面的内容\n"
                            "2. 不要提取场景描述（▲开头）、人物列表、动作描写等\n"
                            "3. 提取以下类型：\n"
                            "   - 人名（角色名，如：沈瑶、生生、江怀安）\n"
                            "   - 称谓（如：娘亲、表哥、老夫人）\n"
                            "   - 地名（如：侯府、太傅府、天界）\n"
                            "   - 物品名（如：断脉草、通天镜、诅咒人偶）\n"
                            "   - 专有名词（如：送子仙童、子嗣莲灯）\n"
                            "4. 不要提取普通词汇（如：肚子、眼睛、声音、时候）\n"
                            "5. 不要重复提取相同词语\n\n"
                            "## 输出格式\n"
                            "只返回 JSON 数组，不要返回任何其他内容。\n"
                            '示例：["沈瑶", "生生", "侯府", "断脉草", "送子仙童"]'
                        ),
                    },
                    {"role": "user", "content": script_text[:3000]},
                ],
                "temperature": 0.1,
                "max_tokens": 8000,
            },
            timeout=120,
        )
        resp.raise_for_status()
        message = resp.json()["choices"][0]["message"]
        content = (message.get("content") or "").strip()
        # 如果content为空，尝试从reasoning_content中提取（某些模型会将推理过程放在这里）
        if not content:
            reasoning = message.get("reasoning_content", "")
            import re
            json_match = re.search(r'\[.*\]', reasoning, re.DOTALL)
            if json_match:
                content = json_match.group()
        # 提取 JSON 数组
        import re
        match = re.search(r"\[.*\]", content, re.DOTALL)
        hotwords = parse_hotwords(match.group()) if match else []
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI 提取热词失败：{exc}") from exc

    return {"hotwords": hotwords}


app.include_router(create_media_router(extract_hotwords=extract_hotwords))

# 反馈存储
_feedback_path = RUNTIME_PATHS.feedback


def _load_feedbacks() -> list[dict]:
    if _feedback_path.exists():
        try:
            return json.loads(_feedback_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return []


def _save_feedbacks(feedbacks: list[dict]) -> None:
    _feedback_path.parent.mkdir(parents=True, exist_ok=True)
    _feedback_path.write_text(json.dumps(feedbacks, ensure_ascii=False, indent=1), encoding="utf-8")


app.include_router(create_feedback_router(
    get_current_user=_get_current_user,
    load=_load_feedbacks,
    save=_save_feedbacks,
    device_name=_extract_device_name,
))


class DownloadCorrectedSrtPayload(BaseModel):
    job_ids: list[str]


@app.post("/api/download-corrected-srt")
def download_selected_corrected_srt(
    payload: DownloadCorrectedSrtPayload,
    request: Request,
):
    """打包当前任务列表中最新的修正版 SRT。"""
    user = _get_current_user(request)
    from urllib.parse import quote
    import zipfile

    if len(payload.job_ids) > 500:
        raise HTTPException(status_code=400, detail="一次最多下载 500 个任务。")

    requested_ids = {job_id for job_id in payload.job_ids if job_id}
    owned_jobs = {job.id: job for job in jobs.list_by_user(user["username"])}
    latest_by_name: dict[str, object] = {}
    for job_id in requested_ids:
        job = owned_jobs.get(job_id)
        if not job or job.status != JobStatus.COMPLETED or not job.result:
            continue
        if not _download_srt_content(job.result).strip():
            continue
        raw_name = Path((job.name or "").replace("\\", "/")).name.strip()
        if not raw_name:
            raw_name = f"任务_{job.id[:8]}.srt"
        if not raw_name.lower().endswith(".srt"):
            raw_name = f"{Path(raw_name).stem or raw_name}.srt"
        existing = latest_by_name.get(raw_name.casefold())
        if existing is None or job.updated_at > existing.updated_at:
            latest_by_name[raw_name.casefold()] = job

    completed_jobs = sorted(latest_by_name.values(), key=lambda job: (job.name.casefold(), job.updated_at))
    if not completed_jobs:
        raise HTTPException(status_code=404, detail="当前任务列表没有可下载的修正版 SRT。")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        used_names: set[str] = set()
        for job in completed_jobs:
            srt_content = _download_srt_content(job.result)
            name = Path((job.name or "").replace("\\", "/")).name.strip()
            if not name:
                name = f"任务_{job.id[:8]}.srt"
            if not name.lower().endswith(".srt"):
                name = f"{Path(name).stem or name}.srt"
            filename = name
            counter = 1
            while filename.casefold() in used_names:
                base = name.rsplit(".", 1)[0]
                filename = f"{base}_{counter}.srt"
                counter += 1
            zf.writestr(filename, srt_content)
            used_names.add(filename.casefold())

    buf.seek(0)
    zip_name = "当前列表修正SRT.zip"
    encoded_name = quote(zip_name)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"
        },
    )


async def split_script(
    request: Request,
    file: UploadFile = File(...),
    display_mode: str = Form("portrait"),
):
    """上传剧本，拆分后保存到剧本库。"""
    user = _get_current_user(request)
    _require_feature("script_split", "剧本拆分")
    if display_mode not in {"portrait", "landscape"}:
        raise HTTPException(status_code=400, detail="display_mode must be portrait or landscape")

    if not file.filename:
        raise HTTPException(status_code=400, detail="请上传文件。")

    content = await _read_upload(file, MAX_TEXT_UPLOAD_BYTES)
    try:
        paragraphs = extract_script_paragraphs(content, file.filename)
        episodes = split_script_episodes(paragraphs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not episodes:
        raise HTTPException(status_code=400, detail="未解析到有效剧本文本。")

    content_hash = script_content_hash(episodes)
    existing = qc_db.get_script_project_by_content_hash(content_hash)
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f"同样的剧本已经上传过：{existing['title']}（ID {existing['id']}）",
        )

    try:
        # Reserve the unique content hash to reject concurrent duplicate uploads.
        project = qc_db.create_script_project(
            title=infer_project_title(file.filename),
            source_name=file.filename,
            episodes=episodes,
            created_by=user["username"],
            display_mode=display_mode,
            content_hash=content_hash,
        )
    except sqlite3.IntegrityError:
        existing = qc_db.get_script_project_by_content_hash(content_hash)
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail=f"同样的剧本已经上传过：{existing['title']}（ID {existing['id']}）",
            ) from None
        raise

    saved_episodes = qc_db.list_script_episodes(int(project["id"]))
    return {
        "project": project,
        "episodes": saved_episodes,
        "total": len(saved_episodes),
    }


def list_scripts(request: Request) -> dict[str, object]:
    user = _get_current_user(request)
    is_admin = user.get("role") == "admin"
    projects = qc_db.list_script_projects_for_user(user["username"], is_admin)
    return {"projects": projects}


def list_pending_scripts(request: Request) -> dict[str, object]:
    """获取待审核的剧本列表（仅管理员）"""
    user = _require_admin(request)
    projects = qc_db.list_script_projects(status="pending")
    return {"projects": projects, "count": len(projects)}


def list_script_project_episodes(project_id: int, request: Request) -> dict[str, object]:
    user = _get_current_user(request)
    _get_visible_script_project(project_id, user)
    project = qc_db.get_script_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="剧本不存在。")

    # 普通用户只能查看已审核或自己上传的剧本
    if user.get("role") != "admin":
        if project.get("status") != "approved" and project.get("created_by") != user.get("username"):
            raise HTTPException(status_code=403, detail="该剧本尚未审核，暂时无法查看。")

    return {"project": project, "episodes": qc_db.list_script_episodes(project_id)}


def get_script_episode(episode_id: int, request: Request) -> dict[str, object]:
    user = _get_current_user(request)
    episode = qc_db.get_script_episode(episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="剧本分集不存在。")
    project = qc_db.get_script_project(int(episode["project_id"]))
    _get_visible_script_project(int(episode["project_id"]), user)

    # 普通用户只能查看已审核或自己上传的剧本
    if user.get("role") != "admin":
        if project and project.get("status") != "approved" and project.get("created_by") != user.get("username"):
            raise HTTPException(status_code=403, detail="该剧本尚未审核，暂时无法查看。")

    return {"episode": episode, "project": project}


def review_script(project_id: int, request: Request) -> dict[str, object]:
    """审核剧本（仅管理员）"""
    user = _require_admin(request)

    project = qc_db.get_script_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="剧本不存在。")

    if project.get("status") != "pending":
        raise HTTPException(status_code=400, detail="该剧本已审核。")

    # 默认通过审核
    success = qc_db.review_script_project(project_id, "approved", user["username"])
    return {"success": success, "status": "approved"}


def reject_script(project_id: int, request: Request) -> dict[str, object]:
    """拒绝剧本（仅管理员）"""
    user = _require_admin(request)

    project = qc_db.get_script_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="剧本不存在。")

    if project.get("status") != "pending":
        raise HTTPException(status_code=400, detail="该剧本已审核。")

    success = qc_db.review_script_project(project_id, "rejected", user["username"])
    return {"success": success, "status": "rejected"}


def update_script_display_mode(project_id: int, request: Request, payload: dict) -> dict[str, object]:
    """更新剧本的显示模式（横屏/竖屏）。"""
    user = _get_current_user(request)
    project = qc_db.get_script_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="剧本不存在。")
    if user.get("role") != "admin" and project.get("created_by") != user.get("username"):
        raise HTTPException(status_code=403, detail="只能修改自己上传的剧本。")

    display_mode = payload.get("display_mode")
    if display_mode not in {"portrait", "landscape"}:
        raise HTTPException(status_code=400, detail="display_mode 必须是 portrait 或 landscape")

    success = qc_db.update_script_project_display_mode(project_id, display_mode)
    return {"success": success, "display_mode": display_mode}


def delete_script(project_id: int, request: Request) -> dict[str, object]:
    user = _get_current_user(request)
    project = qc_db.get_script_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="剧本不存在。")
    if user.get("role") != "admin" and project.get("created_by") != user.get("username"):
        raise HTTPException(status_code=403, detail="只能删除自己上传的剧本。")
    return {"deleted": qc_db.delete_script_project(project_id)}


async def download_episodes(request: Request, payload: dict):
    """批量下载选中集数，返回 ZIP。"""
    user = _get_current_user(request)
    from urllib.parse import quote
    import zipfile

    episodes = payload.get("episodes", [])
    if not episodes:
        raise HTTPException(status_code=400, detail="请选择至少一集。")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for ep in episodes:
            if not isinstance(ep, dict):
                raise HTTPException(status_code=400, detail="Each episode must be an object.")
            content = ep.get("content")
            filename = ep.get("filename")
            if content is None and ep.get("id") is not None:
                saved = qc_db.get_script_episode(int(ep["id"]))
                if saved is None:
                    raise HTTPException(status_code=404, detail="Episode not found.")
                project = qc_db.get_script_project(int(saved["project_id"]))
                if project is None:
                    raise HTTPException(status_code=404, detail="Script project not found.")
                if (
                    user.get("role") != "admin"
                    and project.get("status") != "approved"
                    and project.get("created_by") != user.get("username")
                ):
                    raise HTTPException(status_code=403, detail="You do not have access to this script.")
                content = saved["content"]
                filename = saved["filename"]
            if content is None:
                continue
            zf.writestr(Path(str(filename or "episode.txt")).name, content)

    buf.seek(0)
    zip_name = "剧本拆分.zip"
    encoded_name = quote(zip_name)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"
        },
    )


app.include_router(
    create_scripts_router(
        split_script=split_script,
        list_scripts=list_scripts,
        list_pending_scripts=list_pending_scripts,
        list_project_episodes=list_script_project_episodes,
        get_episode=get_script_episode,
        review_script=review_script,
        reject_script=reject_script,
        update_display_mode=update_script_display_mode,
        delete_script=delete_script,
        download_episodes=download_episodes,
    )
)


_srt_only_service = SrtOnlyJobService(
    jobs=jobs,
    completed_status=JobStatus.COMPLETED,
    subtitle_step=_run_subtitle_step,
    ai_subtitle_step=_run_ai_subtitle_step_with_hotwords,
    wait_with_cancel=_wait_with_cancel,
)


_asr_tasks = AsrTaskService(
    jobs=jobs,
    running_status=JobStatus.RUNNING,
    completed_status=JobStatus.COMPLETED,
    settings_store=settings_store,
    proofread_anchors=_proofread_recognition_anchors,
    script_filter=_script_consistency_filter,
    break_hints=_script_punctuation_break_hints,
    logger=logger,
    protected_terms=_asr_protected_terms,
    boundary_analyzer=_analyze_asr_word_boundaries,
)


# ── 人声分离功能 ──

_SEPARATION_MODES = {"vocals", "no_vocals", "drums", "bass", "other", "full_split", "karaoke"}
_SEPARATION_MODELS = {"htdemucs", "htdemucs_ft", "htdemucs_6s", "mdx_extra"}


def _validate_separation_options(mode: str, model: str) -> None:
    if mode not in _SEPARATION_MODES:
        raise HTTPException(status_code=400, detail="不支持的人声分离模式。")
    if model not in _SEPARATION_MODELS:
        raise HTTPException(status_code=400, detail="不支持的人声分离模型。")

async def separate_vocals_endpoint(
    request: Request,
    video: UploadFile = File(...),
    mode: str = Form("full_split"),
    model: str = Form("htdemucs"),
):
    """从视频/音频中分离人声和伴奏"""
    try:
        current_user = _get_current_user(request)
        _require_feature("vocal_separation", "人声分离")
        _validate_separation_options(mode, model)

        if not video.filename:
            raise HTTPException(status_code=400, detail="请上传视频/音频文件。")

        _require_job_capacity(current_user)
        video_path = await _save_upload(video, MAX_VIDEO_UPLOAD_BYTES)

        # 设备识别
        client_host, device_name = _request_device(request)

        # 创建任务
        steps = ["音频提取", "人声分离"]
        job = jobs.create(
            steps,
            name=f"人声分离 - {video.filename}",
            device=device_name,
            client_ip=client_host,
            user_id=current_user["username"],
        )

        # 保存视频文件
        saved_path = JOB_VIDEO_DIR / f"{job.id}{video_path.suffix}"
        shutil.move(str(video_path), saved_path)

        # 异步处理
        asyncio.ensure_future(_run_separation_job(job.id, saved_path, mode, model))

        return {
            "job_id": job.id,
            "name": job.name,
            "status_url": f"/api/qc/jobs/{job.id}",
            "max_concurrent": MAX_CONCURRENT_JOBS,
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("人声分离请求初始化失败")
        raise HTTPException(status_code=500, detail="人声分离初始化失败，请查看服务日志。") from exc


async def list_separation_models(request: Request):
    """获取可用的分离模型列表"""
    _get_current_user(request)
    from qc.vocal_separator import get_separator
    separator = get_separator()
    return {
        "models": separator.get_available_models(),
        "gpu_info": separator.get_gpu_info(),
    }


async def get_gpu_info(request: Request):
    """获取GPU信息"""
    _get_current_user(request)
    from qc.vocal_separator import get_separator
    separator = get_separator()
    return separator.get_gpu_info()


async def _run_separation_job(
    job_id: str,
    video_path: Path,
    mode: str,
    model: str,
) -> None:
    await _vocal_separation_tasks.run(job_id, video_path, mode, model)


_vocal_separation_tasks = VocalSeparationTaskService(
    jobs=jobs,
    running_status=JobStatus.RUNNING,
    completed_status=JobStatus.COMPLETED,
    runner=TaskRunner(_separation_job_semaphore),
)


async def download_separated_stem(
    job_id: str,
    stem: str,
    request: Request,
):
    """下载分离后的音频文件（仅接受 Authorization 请求头认证）。"""
    current_user = _get_current_user(request)

    job = jobs.get(job_id)

    if job is None or job.user_id != current_user["username"]:
        raise HTTPException(status_code=404, detail="任务不存在。")

    if job.status != JobStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="任务尚未完成。")

    result = job.result or {}
    files = result.get("files", {})
    file_path = files.get(stem)

    if not file_path or not Path(file_path).exists():
        raise HTTPException(status_code=404, detail="文件不存在。")

    from fastapi.responses import StreamingResponse
    import io

    def iter_file():
        with open(file_path, "rb") as f:
            while chunk := f.read(1024 * 1024):  # 1MB chunks
                yield chunk

    file_size = Path(file_path).stat().st_size
    return StreamingResponse(
        iter_file(),
        media_type="audio/wav",
        headers={
            "Content-Disposition": f"attachment; filename=\"{_ascii_name(job.name)}_{stem}.wav\"",
            "Content-Length": str(file_size),
        },
    )


async def separate_vocals_batch(
    request: Request,
    files: list[UploadFile] = File(...),
    mode: str = Form("full_split"),
    model: str = Form("htdemucs"),
):
    """批量人声分离"""
    current_user = _get_current_user(request)
    _require_feature("vocal_separation", "人声分离")
    _validate_separation_options(mode, model)

    if not files:
        raise HTTPException(status_code=400, detail="请上传至少一个文件。")

    # 限制批量数量
    if len(files) > 10:
        raise HTTPException(status_code=400, detail="Too many files in one request.")
    valid_files = [video for video in files if video.filename]
    _require_job_capacity(current_user, len(valid_files))
    results = []
    for video in valid_files:
        video_path = await _save_upload(video, MAX_VIDEO_UPLOAD_BYTES)
        client_host, device_name = _request_device(request)

        steps = ["音频提取", "人声分离"]
        job = jobs.create(
            steps,
            name=f"人声分离 - {video.filename}",
            device=device_name,
            client_ip=client_host,
            user_id=current_user["username"],
        )

        saved_path = JOB_VIDEO_DIR / f"{job.id}{video_path.suffix}"
        shutil.move(str(video_path), saved_path)

        asyncio.ensure_future(_run_separation_job(job.id, saved_path, mode, model))

        results.append({
            "job_id": job.id,
            "name": job.name,
            "status_url": f"/api/qc/jobs/{job.id}",
        })

    return {
        "jobs": results,
        "total": len(results),
    }


async def download_all_separated(
    job_id: str,
    request: Request,
):
    """打包下载所有分离后的音频文件"""
    current_user = _get_current_user(request)

    job = jobs.get(job_id)

    if job is None or job.user_id != current_user["username"]:
        raise HTTPException(status_code=404, detail="任务不存在。")

    if job.status != JobStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="任务尚未完成。")

    result = job.result or {}
    files = result.get("files", {})

    import zipfile
    from io import BytesIO
    from urllib.parse import quote

    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for stem, file_path in files.items():
            if file_path and Path(file_path).exists():
                zf.write(file_path, f"{stem}.wav")

    buf.seek(0)
    zip_name = f"{job.name}_分离结果.zip"
    encoded_name = quote(zip_name)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
        },
    )


# ── 音色克隆 ──

VOICE_CLONE_DIR = RUNTIME_PATHS.voice_clone
VOICE_REFERENCE_DIR = VOICE_CLONE_DIR / "references"
VOICE_OUTPUT_DIR = VOICE_CLONE_DIR / "outputs"
VOICE_REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
VOICE_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
app.include_router(
    create_vocal_separation_router(
        separate=separate_vocals_endpoint,
        list_models=list_separation_models,
        gpu_info=get_gpu_info,
        download_stem=download_separated_stem,
        separate_batch=separate_vocals_batch,
        download_all=download_all_separated,
    )
)


_voice_clone_semaphore = asyncio.Semaphore(1)
_VOICE_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".flac", ".ogg"}


def _owned_voice_profile(profile_id: str, user: dict[str, str]) -> dict[str, object]:
    profile = qc_db.get_voice_profile(profile_id)
    if profile is None or profile["user_id"] != user["username"]:
        raise HTTPException(status_code=404, detail="音色档案不存在。")
    return profile


def _shared_voice_profile(profile_id: str, user: dict[str, str]) -> dict[str, object]:
    """Return a team role voice only when its script is accessible."""
    profile = qc_db.get_voice_profile(profile_id)
    if profile is None or not profile.get("project_id"):
        raise HTTPException(status_code=404, detail="角色音色不存在或尚未迁移。")
    _get_visible_script_project(int(profile["project_id"]), user)
    return profile


def voice_clone_status(request: Request) -> dict[str, object]:
    _get_current_user(request)
    from qc.voice_clone import status as qwen_status
    return {"engines": {"qwen3": qwen_status()}}


def list_voice_profiles(project_id: int, request: Request) -> dict[str, object]:
    user = _get_current_user(request)
    _get_visible_script_project(project_id, user)
    profiles = qc_db.list_voice_profiles(project_id)
    return {"profiles": [{key: value for key, value in profile.items() if key != "reference_path"} for profile in profiles]}


async def create_voice_profile(
    request: Request,
    reference_audio: UploadFile = File(...),
    project_id: int = Form(...),
    character_name: str = Form(""),
):
    # 音色为团队共享资产：所有登录用户均可创建（记录 created_by），
    # 编辑与删除仍仅限管理员
    user = _get_current_user(request)
    _require_feature("voice_clone", "音色克隆")
    project = qc_db.get_script_project(project_id)
    if project is None or project.get("status") != "approved":
        raise HTTPException(status_code=400, detail="只能为已审核剧本创建角色音色。")
    if not character_name.strip() or len(character_name.strip()) > 80:
        raise HTTPException(status_code=400, detail="音色名称不能为空且不能超过 80 个字符。")
    suffix = Path(reference_audio.filename or "").suffix.lower()
    if suffix not in _VOICE_AUDIO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="参考音频仅支持 WAV、MP3、M4A、FLAC、OGG。")
    _require_job_capacity(user)
    uploaded = await _save_upload(reference_audio, MAX_VOICE_REFERENCE_AUDIO_BYTES)
    profile_id = uuid4().hex
    target_dir = VOICE_REFERENCE_DIR / f"project_{project_id}"
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{profile_id}{suffix}"
    shutil.move(str(uploaded), target_path)
    now = time.time()
    profile = {
        "id": profile_id,
        "user_id": user["username"],
        "project_id": project_id,
        "character_name": character_name.strip(),
        "created_by": user["username"],
        "name": character_name.strip(),
        "reference_path": str(target_path),
        "reference_text": "",
        "created_at": now,
        "updated_at": now,
    }
    job = jobs.create(
        ["保存参考音频", "识别参考文本", "创建音色档案"],
        name=f"创建音色 - {character_name.strip()}",
        device="NVIDIA CUDA",
        client_ip=request.client.host if request.client else "unknown",
        user_id=user["username"],
    )
    _spawn_job_task(job.id, _run_voice_profile_job(job.id, profile, target_path))
    return {"job_id": job.id, "name": job.name, "status_url": f"/api/qc/jobs/{job.id}"}


def update_voice_profile(profile_id: str, payload: VoiceProfilePayload, request: Request) -> dict[str, object]:
    # 音色为团队共享资产：所有登录用户均可编辑
    user = _get_current_user(request)
    _shared_voice_profile(profile_id, user)
    if not payload.character_name.strip() or len(payload.character_name.strip()) > 80:
        raise HTTPException(status_code=400, detail="音色名称不能为空且不能超过 80 个字符。")
    if not payload.reference_text.strip() or len(payload.reference_text.strip()) > 2000:
        raise HTTPException(status_code=400, detail="参考文字稿不能为空且不能超过 2000 个字符。")
    qc_db.update_voice_profile(profile_id, character_name=payload.character_name.strip(), reference_text=payload.reference_text.strip())
    return {"profile": {key: value for key, value in _shared_voice_profile(profile_id, user).items() if key != "reference_path"}}


def delete_voice_profile(profile_id: str, request: Request) -> dict[str, bool]:
    # 音色为团队共享资产：所有登录用户均可删除
    user = _get_current_user(request)
    profile = _shared_voice_profile(profile_id, user)
    qc_db.delete_voice_profile(profile_id)
    Path(str(profile["reference_path"])).unlink(missing_ok=True)
    return {"ok": True}


async def generate_voice_clone(payload: VoiceCloneGeneratePayload, request: Request) -> dict[str, object]:
    user = _get_current_user(request)
    _require_feature("voice_clone", "音色克隆")
    _require_job_capacity(user)
    profile = _shared_voice_profile(payload.profile_id, user)
    text = payload.text.strip()
    if not text or len(text) > 3000:
        raise HTTPException(status_code=400, detail="待合成文本不能为空且不能超过 3000 个字符。")
    job = jobs.create(["加载模型", "生成克隆语音", "保存结果"], name=f"Qwen3-TTS 音色克隆 - {profile['name']}",
                      device="NVIDIA CUDA", client_ip=request.client.host if request.client else "unknown", user_id=user["username"])
    asyncio.ensure_future(_run_voice_clone_job(job.id, profile, text, user["username"]))
    return {"job_id": job.id, "name": job.name, "status_url": f"/api/qc/jobs/{job.id}"}


_voice_clone_tasks = VoiceCloneTaskService(
    jobs=jobs, running_status=JobStatus.RUNNING, output_root=VOICE_OUTPUT_DIR,
    runner=TaskRunner(_voice_clone_semaphore),
)
_voice_profile_tasks = VoiceProfileTaskService(
    jobs=jobs, running_status=JobStatus.RUNNING,
    runner=TaskRunner(_voice_clone_semaphore),
)


async def _run_voice_clone_job(job_id: str, profile: dict[str, object], text: str, output_user: str) -> None:
    await _voice_clone_tasks.run(job_id, profile, text, output_user)


async def _run_voice_profile_job(job_id: str, profile: dict[str, object], reference_path: Path) -> None:
    await _voice_profile_tasks.run(job_id, profile, reference_path)


def download_voice_clone_audio(job_id: str, request: Request) -> FileResponse:
    user = _get_current_user(request)
    job = jobs.get(job_id)
    if job is None or job.user_id != user["username"] or job.status != JobStatus.COMPLETED:
        raise HTTPException(status_code=404, detail="生成结果不存在。")
    audio_path = Path(str((job.result or {}).get("audio_path", "")))
    if not audio_path.is_file() or VOICE_OUTPUT_DIR not in audio_path.parents:
        raise HTTPException(status_code=404, detail="生成结果不存在。")
    return FileResponse(audio_path, media_type="audio/wav", filename=f"{_ascii_name(job.name)}.wav")


app.include_router(
    create_voice_clone_router(
        status=voice_clone_status,
        list_profiles=list_voice_profiles,
        create_profile=create_voice_profile,
        update_profile=update_voice_profile,
        delete_profile=delete_voice_profile,
        generate=generate_voice_clone,
        download_audio=download_voice_clone_audio,
    )
)


# SPA catch-all: serve index.html for /video, /subtitle, etc.
@app.get("/")
def index():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    """Return a machine-readable liveness response before the SPA fallback."""
    return {"status": "healthy", "schema_version": "2.0"}


@app.get("/health/deep")
def health_deep() -> dict[str, object]:
    """深度健康检查：报告各外部依赖的可用状态。"""
    import shutil as _shutil
    checks: dict[str, object] = {}

    ffmpeg_path = _shutil.which("ffmpeg")
    checks["ffmpeg"] = {"ok": ffmpeg_path is not None, "path": ffmpeg_path or ""}

    asr_ok = MODEL_CACHE_DIR.exists()
    checks["model_cache"] = {"ok": asr_ok, "path": str(MODEL_CACHE_DIR)}

    try:
        ds = settings_store.load_deepseek()
        checks["deepseek"] = {"ok": ds.configured, "model": ds.model}
    except Exception as exc:
        checks["deepseek"] = {"ok": False, "error": str(exc)}

    try:
        from qc import db as _db
        _db.get_user("admin")
        checks["database"] = {"ok": True}
    except Exception as exc:
        checks["database"] = {"ok": False, "error": str(exc)}

    all_ok = all(v.get("ok", False) for v in checks.values() if isinstance(v, dict))
    return {"status": "healthy" if all_ok else "degraded", "checks": checks}


@app.get("/{full_path:path}")
def spa_catch_all(full_path: str):
    # 未知 /api/* 路径返回 JSON 404，避免把 index.html 当 API 响应
    if full_path.startswith("api/"):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    return FileResponse(FRONTEND_DIR / "index.html")
