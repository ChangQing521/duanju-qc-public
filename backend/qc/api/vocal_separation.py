"""Vocal-separation route registration."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter


def create_router(
    *,
    separate: Callable[..., object],
    list_models: Callable[..., object],
    gpu_info: Callable[..., object],
    download_stem: Callable[..., object],
    separate_batch: Callable[..., object],
    download_all: Callable[..., object],
) -> APIRouter:
    router = APIRouter()
    router.add_api_route("/api/separate-vocals", separate, methods=["POST"])
    router.add_api_route("/api/separate-vocals/models", list_models, methods=["GET"])
    router.add_api_route("/api/separate-vocals/gpu-info", gpu_info, methods=["GET"])
    router.add_api_route("/api/separate-vocals/download/{job_id}/{stem}", download_stem, methods=["GET"])
    router.add_api_route("/api/separate-vocals/batch", separate_batch, methods=["POST"])
    router.add_api_route("/api/separate-vocals/download-all/{job_id}", download_all, methods=["GET"])
    return router
