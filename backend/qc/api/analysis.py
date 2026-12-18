"""Synchronous subtitle-analysis route registration."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter


def create_router(*, check_subtitle_chars: Callable[..., object]) -> APIRouter:
    router = APIRouter()
    router.add_api_route("/api/qc/check-subtitle-chars", check_subtitle_chars, methods=["POST"])
    return router
