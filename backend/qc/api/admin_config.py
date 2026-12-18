"""Administration session and configuration route registration."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter


def create_router(*, list_sessions: Callable[..., object], get_config: Callable[..., object], update_config: Callable[..., object]) -> APIRouter:
    router = APIRouter()
    router.add_api_route("/api/admin/sessions", list_sessions, methods=["GET"])
    router.add_api_route("/api/admin/config", get_config, methods=["GET"])
    router.add_api_route("/api/admin/config", update_config, methods=["PUT"])
    return router
