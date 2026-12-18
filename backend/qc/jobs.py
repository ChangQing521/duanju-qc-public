from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
import threading
import time
from typing import Any, Protocol
from uuid import uuid4

from qc import db


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_JOB_STATUSES = frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED})


class CancelledJobError(RuntimeError):
    pass


@dataclass
class JobStep:
    name: str
    status: str = JobStatus.PENDING
    progress: float = 0.0
    message: str | None = None
    eta_seconds: int | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "progress": round(self.progress, 3),
            "message": self.message,
            "eta_seconds": self.eta_seconds,
            "error": self.error,
        }


@dataclass
class Job:
    id: str
    name: str
    status: JobStatus
    created_at: float
    updated_at: float
    steps: list[JobStep]
    result: dict[str, Any] | None = None
    error: str | None = None
    device: str = ""
    client_ip: str = ""
    user_id: str = ""
    needs_confirmation: bool = False
    confirmation_type: str | None = None
    confirmation_data: dict[str, Any] | None = None

    @property
    def progress(self) -> float:
        if not self.steps:
            return 0.0
        return round(sum(step.progress for step in self.steps) / len(self.steps), 3)

    @property
    def eta_seconds(self) -> int | None:
        etas = [step.eta_seconds for step in self.steps if step.eta_seconds is not None]
        return max(etas) if etas else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.id,
            "name": self.name,
            "status": self.status,
            "progress": self.progress,
            "eta_seconds": self.eta_seconds,
            "steps": [step.to_dict() for step in self.steps],
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "device": self.device,
            "client_ip": self.client_ip,
            "user_id": self.user_id,
            "needs_confirmation": self.needs_confirmation,
            "confirmation_type": self.confirmation_type,
            "confirmation_data": self.confirmation_data,
        }

    def _persist(self) -> None:
        """写入/更新数据库。"""
        db.update_job(
            self.id,
            name=self.name,
            status=self.status,
            updated_at=self.updated_at,
            steps=[s.to_dict() for s in self.steps],
            result=self.result,
            error=self.error,
        )


def _dict_to_job(d: dict[str, Any]) -> Job:
    return Job(
        id=d["id"],
        name=d["name"],
        status=JobStatus(d["status"]),
        created_at=d["created_at"],
        updated_at=d["updated_at"],
        steps=[
            JobStep(
                name=s["name"],
                status=s.get("status", JobStatus.COMPLETED),
                progress=s.get("progress", 1.0),
                message=s.get("message"),
                eta_seconds=s.get("eta_seconds", 0),
                error=s.get("error"),
            )
            for s in d.get("steps", [])
        ],
        result=d.get("result"),
        error=d.get("error"),
        device=d.get("device", ""),
        client_ip=d.get("client_ip", ""),
        user_id=d.get("user_id", ""),
        needs_confirmation=d.get("needs_confirmation", False),
        confirmation_type=d.get("confirmation_type"),
        confirmation_data=d.get("confirmation_data"),
    )


_last_updated_at = 0.0
_update_lock = threading.Lock()


def _monotonic_now() -> float:
    """返回严格递增的时间戳，避免同微秒并发写入时排序倒挂。"""
    global _last_updated_at
    with _update_lock:
        now = time.time()
        if now <= _last_updated_at:
            now = _last_updated_at + 1e-6
        _last_updated_at = now
        return now


class JobStoreProtocol(Protocol):
    """后台服务依赖的任务存储最小接口（结构类型）。

    与 :class:`JobStore` 结构兼容；测试里的 FakeJobs 只需实现用到的方法。
    """

    def start(self, job_id: str) -> None: ...

    def get_cancel_event(self, job_id: str) -> threading.Event: ...

    def is_cancelled(self, job_id: str) -> bool: ...

    def update_step(
        self,
        job_id: str,
        step_name: str,
        *,
        status: str,
        progress: float,
        message: str | None = ...,
        eta_seconds: int | None = ...,
        error: str | None = ...,
    ) -> None: ...

    def complete(self, job_id: str, result: dict[str, Any]) -> None: ...

    def fail(self, job_id: str, error: str) -> None: ...

    def cancel(self, job_id: str) -> bool: ...

    def publish_result(self, job_id: str, result: dict[str, Any]) -> None: ...

    def request_confirmation(
        self,
        job_id: str,
        confirmation_type: str,
        confirmation_data: dict[str, Any],
    ) -> None: ...

    def wait_for_confirmation(self, job_id: str, timeout: float = ...) -> bool: ...

    def get(self, job_id: str) -> Job | None: ...


@dataclass
class JobStore:
    """任务存储（SQLite 后端，内存缓存活跃任务 + 取消事件）。"""

    _lock: threading.Lock = field(default_factory=threading.Lock)
    _state_lock: threading.Lock = field(default_factory=threading.Lock)  # 保护任务状态读改写
    _cancel_events: dict[str, threading.Event] = field(default_factory=dict)
    # 确认事件与取消事件分离：取消用 _cancel_events，用户确认用 _confirmation_events
    _confirmation_events: dict[str, threading.Event] = field(default_factory=dict)

    def create(self, step_names: list[str], name: str = "未命名任务", device: str = "", client_ip: str = "", user_id: str = "") -> Job:
        now = _monotonic_now()
        job = Job(
            id=uuid4().hex,
            name=name or "未命名任务",
            status=JobStatus.PENDING,
            created_at=now,
            updated_at=now,
            steps=[JobStep(name=n) for n in step_names],
            device=device,
            client_ip=client_ip,
            user_id=user_id,
        )
        with self._lock:
            self._cancel_events[job.id] = threading.Event()
        # 写入数据库
        db.insert_job({
            "id": job.id,
            "name": job.name,
            "status": job.status,
            "created_at": job.created_at,
            "updated_at": job.updated_at,
            "steps": [s.to_dict() for s in job.steps],
            "result": None,
            "error": None,
            "device": device,
            "client_ip": client_ip,
            "user_id": user_id,
        })
        return job

    def get(self, job_id: str) -> Job | None:
        d = db.get_job(job_id)
        return _dict_to_job(d) if d else None

    def list(self) -> list[Job]:
        return [_dict_to_job(d) for d in db.list_jobs()]

    def list_by_user(self, user_id: str) -> list[Job]:
        return [_dict_to_job(d) for d in db.list_jobs(user_id=user_id)]

    def start(self, job_id: str) -> None:
        d = db.get_job(job_id)
        if not d or d["status"] != JobStatus.PENDING:
            return
        db.update_job(job_id, status=JobStatus.RUNNING, updated_at=_monotonic_now())

    def update_step(
        self,
        job_id: str,
        step_name: str,
        *,
        status: str,
        progress: float,
        message: str | None = None,
        eta_seconds: int | None = None,
        error: str | None = None,
    ) -> None:
        with self._state_lock:
            d = db.get_job(job_id)
            if not d or d["status"] in TERMINAL_JOB_STATUSES:
                return
            steps = d["steps"]
            for step in steps:
                if step["name"] == step_name:
                    step["status"] = status
                    step["progress"] = max(0.0, min(progress, 1.0))
                    if message is not None:
                        step["message"] = message
                    step["eta_seconds"] = eta_seconds
                    step["error"] = error
                    break
            new_status = self._derive_status(steps, d["status"])
            updated_at = _monotonic_now()
            db.update_job(job_id, status=new_status, updated_at=updated_at, steps=steps)

    def complete(self, job_id: str, result: dict[str, Any]) -> None:
        with self._state_lock:
            self._complete_inner(job_id, result)

    def _complete_inner(self, job_id: str, result: dict[str, Any]) -> None:
        d = db.get_job(job_id)
        # Terminal tasks are immutable.  Workers may finish after a user
        # cancellation or another worker failure, but must not overwrite the
        # outcome that the client has already observed.
        if not d or d["status"] in TERMINAL_JOB_STATUSES:
            self._cleanup_event(job_id)
            return
        steps = d["steps"]
        for step in steps:
            step["status"] = JobStatus.COMPLETED
            step["progress"] = 1.0
            step["eta_seconds"] = 0
        updated_at = _monotonic_now()
        db.update_job(
            job_id,
            status=JobStatus.COMPLETED,
            updated_at=updated_at,
            steps=steps,
            result=result,
            error=None,
        )
        self._cleanup_event(job_id)

    def publish_result(self, job_id: str, result: dict[str, Any]) -> None:
        """Publish an in-progress result snapshot for clients that poll a job."""
        d = db.get_job(job_id)
        if not d or d["status"] in TERMINAL_JOB_STATUSES:
            return
        updated_at = _monotonic_now()
        db.update_job(job_id, updated_at=updated_at, result=result)

    def fail(self, job_id: str, error: str) -> None:
        with self._state_lock:
            self._fail_inner(job_id, error)

    def _fail_inner(self, job_id: str, error: str) -> None:
        d = db.get_job(job_id)
        if not d or d["status"] in TERMINAL_JOB_STATUSES:
            self._cleanup_event(job_id)
            return
        db.update_job(job_id, status=JobStatus.FAILED, updated_at=_monotonic_now(), error=error)
        self._cleanup_event(job_id)

    def _cleanup_event(self, job_id: str) -> None:
        with self._lock:
            self._cancel_events.pop(job_id, None)
            self._confirmation_events.pop(job_id, None)

    def cancel(self, job_id: str) -> bool:
        d = db.get_job(job_id)
        if not d or d["status"] not in (JobStatus.PENDING, JobStatus.RUNNING):
            return False
        with self._lock:
            event = self._cancel_events.get(job_id)
            if event is None:
                # A process restart clears in-memory events; create one so
                # the persisted job can still be cancelled consistently.
                event = threading.Event()
                self._cancel_events[job_id] = event
            event.set()
        steps = d["steps"]
        for step in steps:
            if step["status"] != JobStatus.COMPLETED:
                step["status"] = JobStatus.CANCELLED
        db.update_job(job_id, status=JobStatus.CANCELLED, updated_at=_monotonic_now(), steps=steps)
        return True

    def request_confirmation(
        self,
        job_id: str,
        confirmation_type: str,
        confirmation_data: dict[str, Any],
    ) -> None:
        """请求用户确认（AI连接失败时使用）。"""
        db.update_job(
            job_id,
            updated_at=_monotonic_now(),
            needs_confirmation=True,
            confirmation_type=confirmation_type,
            confirmation_data=confirmation_data,
        )
        # 为本次确认请求创建独立事件，等待用户决定
        with self._lock:
            self._confirmation_events[job_id] = threading.Event()

    def confirm(self, job_id: str, confirmed: bool) -> None:
        """用户确认后更新任务状态，并唤醒等待确认的 worker。"""
        db.update_job(
            job_id,
            updated_at=_monotonic_now(),
            needs_confirmation=False,
            confirmation_type=None,
            confirmation_data=None,
        )
        with self._lock:
            event = self._confirmation_events.get(job_id)
        # 先唤醒 worker：事件置位后即使随后被从字典移除也保持已置位
        if event is not None:
            event.set()
        # 用户拒绝重试 → 任务标记失败（worker 读到失败状态后返回 False）
        if not confirmed:
            self.fail(job_id, "用户取消了AI重试")

    def wait_for_confirmation(self, job_id: str, timeout: float = 300) -> bool:
        """等待用户确认，返回 True 表示用户确认重试，False 表示拒绝/取消/超时。"""
        with self._lock:
            event = self._confirmation_events.get(job_id)
        if event is None:
            return False
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            if event.wait(min(0.5, remaining)):
                break
            # 等待期间任务被取消：立即返回，不要阻塞满超时时间
            if self.is_cancelled(job_id):
                return False
        # 事件被置位：根据任务最终状态区分“确认重试”与“拒绝/取消”
        d = db.get_job(job_id)
        if d and d["status"] in (JobStatus.FAILED, JobStatus.CANCELLED):
            return False
        return True

    def delete(self, job_id: str) -> bool:
        d = db.get_job(job_id)
        if d is None:
            return False
        if d["status"] in (JobStatus.PENDING, JobStatus.RUNNING):
            return False
        with self._lock:
            self._cancel_events.pop(job_id, None)
            self._confirmation_events.pop(job_id, None)
        return db.delete_job(job_id)

    def clear_finished(self) -> int:
        # 清理已完成任务的 cancel_events
        with self._lock:
            for jid in list(self._cancel_events.keys()):
                d = db.get_job(jid)
                if d and d["status"] in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
                    self._cancel_events.pop(jid, None)
                    self._confirmation_events.pop(jid, None)
        return db.delete_jobs_by_user("", statuses=[JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED])

    def cleanup_cancel_events(self) -> int:
        """清理所有已完成任务的 cancel_events（定期调用）。"""
        with self._lock:
            to_remove = []
            for jid, event in self._cancel_events.items():
                if event.is_set():
                    to_remove.append(jid)
            for jid in to_remove:
                del self._cancel_events[jid]
            # 已置位的确认事件同样不再需要保留
            for jid, event in list(self._confirmation_events.items()):
                if event.is_set():
                    del self._confirmation_events[jid]
            return len(to_remove)

    def get_device_stats(self) -> list[dict[str, Any]]:
        return db.get_device_stats()

    def is_cancelled(self, job_id: str) -> bool:
        with self._lock:
            event = self._cancel_events.get(job_id)
            return event.is_set() if event else False

    def get_cancel_event(self, job_id: str) -> threading.Event:
        with self._lock:
            event = self._cancel_events.get(job_id)
            if event is None:
                event = threading.Event()
                self._cancel_events[job_id] = event
            return event

    @staticmethod
    def _derive_status(steps: list[dict], current: str) -> str:
        if current == JobStatus.CANCELLED:
            return JobStatus.CANCELLED
        if any(s["status"] == JobStatus.FAILED for s in steps):
            return JobStatus.FAILED
        # Step completion precedes publishing the final result.  Only
        # ``complete()`` may transition the job to COMPLETED, otherwise a
        # worker that updates its last step before its result would become
        # terminal and the result could no longer be persisted.
        if all(s["status"] == JobStatus.COMPLETED for s in steps):
            return current
        if any(s["status"] == JobStatus.RUNNING for s in steps):
            return JobStatus.RUNNING
        return current
