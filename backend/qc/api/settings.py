"""Settings routes with legacy URLs and response shapes preserved."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from qc.deepseek import DeepSeekError
from qc.settings import DeepSeekSettings, RewriteRule, SettingsStore
from qc.subtitle import SubtitleEntry


class DeepSeekSettingsPayload(BaseModel):
    api_key: str = ""
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-v4-flash"
    preserve_api_key: bool = False


class RewriteRulePayload(BaseModel):
    source: str = ""
    target: str = ""


class RewriteRulesPayload(BaseModel):
    rules: list[RewriteRulePayload] = []


def create_router(
    *,
    settings_store: Callable[[], SettingsStore],
    get_current_user: Callable[[Request], dict[str, str]],
    require_admin: Callable[[Request], dict[str, str]],
    is_safe_ai_base_url: Callable[[str], bool],
    deepseek_client: Callable[[], Any],
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/settings/deepseek")
    def get_deepseek_settings(request: Request) -> dict[str, object]:
        get_current_user(request)
        return settings_store().load_deepseek().public_dict()

    @router.put("/api/settings/deepseek")
    def put_deepseek_settings(payload: DeepSeekSettingsPayload, request: Request) -> dict[str, object]:
        require_admin(request)
        if payload.base_url and not is_safe_ai_base_url(payload.base_url):
            raise HTTPException(status_code=400, detail="base_url 必须使用受信任的 HTTPS AI 服务主机。")
        store = settings_store()
        existing = store.load_deepseek()
        api_key = existing.api_key if payload.preserve_api_key and not payload.api_key.strip() else payload.api_key
        settings = store.save_deepseek(DeepSeekSettings(api_key=api_key, base_url=payload.base_url, model=payload.model))
        return settings.public_dict()

    @router.get("/api/settings/rewrite-rules")
    def get_rewrite_rules(request: Request) -> dict[str, object]:
        get_current_user(request)
        return {"rules": [rule.to_dict() for rule in settings_store().load_rewrite_rules()]}

    @router.put("/api/settings/rewrite-rules")
    def put_rewrite_rules(payload: RewriteRulesPayload, request: Request) -> dict[str, object]:
        require_admin(request)
        rules = settings_store().save_rewrite_rules([RewriteRule(source=item.source, target=item.target) for item in payload.rules])
        return {"rules": [rule.to_dict() for rule in rules]}

    @router.get("/api/settings/rewrite-rules/export")
    def export_rewrite_rules(request: Request) -> dict[str, object]:
        get_current_user(request)
        return {"rules": [rule.to_dict() for rule in settings_store().load_rewrite_rules()], "version": 1}

    @router.post("/api/settings/deepseek/test")
    def test_deepseek_settings(request: Request) -> dict[str, bool]:
        require_admin(request)
        settings = settings_store().load_deepseek()
        if not settings.configured:
            raise HTTPException(status_code=400, detail="请先在 AI 设置中填写 API Key。")
        sample = SubtitleEntry(index=1, start_ms=0, end_ms=1000, lines=["测试字幕"])
        try:
            deepseek_client().proofread_batch(settings=settings, script_text="测试字幕。", entries=[sample])
        except DeepSeekError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"ok": True}

    return router
