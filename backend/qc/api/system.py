"""Small read-only system routes kept independent from application globals."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request


def create_router(
    *,
    get_current_user: Callable[[Request], dict[str, str]],
    get_status: Callable[[dict[str, str]], dict[str, object]],
    feature_provider: Callable[[], dict[str, bool]],
) -> APIRouter:
    """Build routes while keeping legacy path and response contracts unchanged."""
    router = APIRouter()

    @router.get("/api/status")
    def get_server_status(request: Request) -> dict[str, object]:
        return get_status(get_current_user(request))

    @router.get("/api/features")
    def get_features(request: Request) -> dict[str, bool]:
        get_current_user(request)
        return feature_provider()

    return router
