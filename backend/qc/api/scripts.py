"""Script-library route registration kept separate from the application entry point."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter


def create_router(
    *,
    split_script: Callable[..., object],
    list_scripts: Callable[..., object],
    list_pending_scripts: Callable[..., object],
    list_project_episodes: Callable[..., object],
    get_episode: Callable[..., object],
    review_script: Callable[..., object],
    reject_script: Callable[..., object],
    update_display_mode: Callable[..., object],
    delete_script: Callable[..., object],
    download_episodes: Callable[..., object],
) -> APIRouter:
    """Register the existing script-library handlers without changing their contract."""
    router = APIRouter()
    router.add_api_route("/api/split-script", split_script, methods=["POST"])
    router.add_api_route("/api/scripts", list_scripts, methods=["GET"])
    router.add_api_route("/api/scripts/pending", list_pending_scripts, methods=["GET"])
    router.add_api_route("/api/scripts/{project_id}/episodes", list_project_episodes, methods=["GET"])
    router.add_api_route("/api/scripts/episodes/{episode_id}", get_episode, methods=["GET"])
    router.add_api_route("/api/scripts/{project_id}/review", review_script, methods=["POST"])
    router.add_api_route("/api/scripts/{project_id}/reject", reject_script, methods=["POST"])
    router.add_api_route("/api/scripts/{project_id}/display-mode", update_display_mode, methods=["PUT"])
    router.add_api_route("/api/scripts/{project_id}", delete_script, methods=["DELETE"])
    router.add_api_route("/api/download-episodes", download_episodes, methods=["POST"])
    return router
