"""Administrator routes for project cache inventory and retention."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field


class CacheConfigPayload(BaseModel):
    enabled: bool = True
    interval_hours: int = Field(default=24, ge=1, le=720)
    retention_days: int = Field(default=7, ge=0, le=3650)
    roots: dict[str, bool] = Field(default_factory=dict)


class CacheCleanupPayload(BaseModel):
    roots: list[str] = Field(default_factory=list)
    retention_days: int | None = Field(default=None, ge=0, le=3650)
    include_manual: bool = False


def create_router(*, manager: object, require_admin: Callable[[Request], dict[str, str]]) -> APIRouter:
    router = APIRouter()

    @router.get("/api/admin/cache/summary")
    def get_summary(request: Request) -> dict[str, object]:
        require_admin(request)
        return manager.summary()

    @router.get("/api/admin/cache/files")
    def get_files(
        request: Request,
        root: str,
        page: int = 1,
        page_size: int = 100,
        prefix: str = "",
    ) -> dict[str, object]:
        require_admin(request)
        try:
            return manager.list_files(root, page=page, page_size=page_size, prefix=prefix)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/admin/cache/config")
    def get_config(request: Request) -> dict[str, object]:
        require_admin(request)
        return manager.load_config()

    @router.put("/api/admin/cache/config")
    def put_config(payload: CacheConfigPayload, request: Request) -> dict[str, object]:
        require_admin(request)
        return manager.save_config(payload.model_dump())

    @router.post("/api/admin/cache/cleanup")
    def cleanup(payload: CacheCleanupPayload, request: Request) -> dict[str, object]:
        require_admin(request)
        try:
            return manager.cleanup(
                root_keys=payload.roots or None,
                retention_days=payload.retention_days,
                include_manual=payload.include_manual,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/admin/cache/migrate-modelscope")
    def migrate_modelscope(request: Request) -> dict[str, object]:
        require_admin(request)
        return manager.migrate_legacy_modelscope()

    return router
