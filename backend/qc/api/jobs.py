"""Read and control routes for existing QC jobs.

Task creation and execution remain in the compatibility entry point while
their orchestration is being separated.  Keeping these routes here makes the
auth/ownership boundary independently testable without changing API paths.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, StreamingResponse


def create_router(
    *,
    list_jobs: Callable[[Request], dict[str, object]],
    get_job: Callable[[str, Request], dict[str, object]],
    get_srt: Callable[[str, Request], StreamingResponse],
    get_video: Callable[[str, Request], FileResponse],
    cancel_job: Callable[[str, Request], dict[str, object]],
    confirm_job: Callable[[str, Request, dict[str, Any]], dict[str, object]],
    delete_job: Callable[[str, Request], dict[str, object]],
    clear_finished: Callable[[Request], dict[str, object]],
    create_job: Callable[..., object] | None = None,
    preview_srt_batch: Callable[..., object] | None = None,
    create_srt_batch: Callable[..., object] | None = None,
    get_srt_batch: Callable[..., object] | None = None,
    retry_job: Callable[..., object] | None = None,
) -> APIRouter:
    router = APIRouter()
    router.get('/api/qc/jobs')(list_jobs)
    router.get('/api/qc/jobs/{job_id}')(get_job)
    router.get('/api/qc/jobs/{job_id}/srt')(get_srt)
    router.get('/api/qc/jobs/{job_id}/video')(get_video)
    router.post('/api/qc/jobs/{job_id}/cancel')(cancel_job)
    router.post('/api/qc/jobs/{job_id}/confirm')(confirm_job)
    router.delete('/api/qc/jobs/{job_id}')(delete_job)
    router.delete('/api/qc/jobs')(clear_finished)
    if create_job is not None:
        router.add_api_route('/api/qc/jobs', create_job, methods=['POST'], status_code=202)
    if preview_srt_batch is not None:
        router.add_api_route('/api/qc/batches/srt/preview', preview_srt_batch, methods=['POST'])
    if create_srt_batch is not None:
        router.add_api_route('/api/qc/batches/srt', create_srt_batch, methods=['POST'], status_code=202)
    if get_srt_batch is not None:
        router.add_api_route('/api/qc/batches/{batch_id}', get_srt_batch, methods=['GET'])
    if retry_job is not None:
        router.add_api_route('/api/qc/jobs/{job_id}/retry', retry_job, methods=['POST'])
    return router
