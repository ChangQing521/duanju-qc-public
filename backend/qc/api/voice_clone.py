"""Voice-clone route registration."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter


def create_router(
    *,
    status: Callable[..., object],
    list_profiles: Callable[..., object],
    create_profile: Callable[..., object],
    update_profile: Callable[..., object],
    delete_profile: Callable[..., object],
    generate: Callable[..., object],
    download_audio: Callable[..., object],
) -> APIRouter:
    """Register existing voice-clone handlers without changing their API."""
    router = APIRouter()
    router.add_api_route("/api/voice-clone/status", status, methods=["GET"])
    router.add_api_route("/api/voice-clone/profiles", list_profiles, methods=["GET"])
    router.add_api_route("/api/voice-clone/profiles", create_profile, methods=["POST"], status_code=202)
    router.add_api_route("/api/voice-clone/profiles/{profile_id}", update_profile, methods=["PUT"])
    router.add_api_route("/api/voice-clone/profiles/{profile_id}", delete_profile, methods=["DELETE"])
    router.add_api_route("/api/voice-clone/generate", generate, methods=["POST"], status_code=202)
    router.add_api_route("/api/voice-clone/jobs/{job_id}/audio", download_audio, methods=["GET"])
    return router
