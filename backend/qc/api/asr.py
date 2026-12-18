"""ASR HTTP route registration."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter


def create_router(*, create_video_to_srt: Callable[..., object]) -> APIRouter:
    router = APIRouter()
    router.add_api_route("/api/video-to-srt", create_video_to_srt, methods=["POST"], status_code=202)
    return router
