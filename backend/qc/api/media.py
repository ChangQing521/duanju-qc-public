"""Media utility route registration."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter


def create_router(
    *,
    extract_hotwords: Callable[..., object] | None = None,
) -> APIRouter:
    router = APIRouter()
    if extract_hotwords is not None:
        router.add_api_route("/api/extract-hotwords", extract_hotwords, methods=["POST"])
    return router
