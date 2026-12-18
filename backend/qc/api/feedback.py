"""Feedback routes kept independent from the application entry point."""
from __future__ import annotations
from collections.abc import Callable
from typing import Any
from fastapi import APIRouter, HTTPException, Request

def create_router(*, get_current_user: Callable[[Request], dict[str, str]], load: Callable[[], list[dict[str, Any]]], save: Callable[[list[dict[str, Any]]], None], device_name: Callable[[str], str]) -> APIRouter:
    router = APIRouter()
    @router.post('/api/feedback', name='submit_feedback')
    async def submit_feedback(request: Request):
        get_current_user(request); body = await request.json(); message = str(body.get('message') or '').strip()
        if not message: raise HTTPException(400, '反馈内容不能为空。')
        rows = load(); rows.append({'id': len(rows) + 1, 'name': str(body.get('name') or '').strip(), 'contact': str(body.get('contact') or '').strip(), 'message': message, 'device': device_name(request.headers.get('user-agent', '')), 'ip': request.client.host if request.client else 'unknown', 'time': __import__('time').strftime('%Y-%m-%d %H:%M:%S'), 'resolved': False}); save(rows); return {'ok': True}
    @router.get('/api/feedback', name='get_feedbacks')
    def get_feedbacks(request: Request) -> dict:
        if get_current_user(request).get('role') != 'admin': raise HTTPException(403, '需要管理员权限。')
        return {'feedbacks': load()}
    @router.post('/api/feedback/{feedback_id}/resolve', name='resolve_feedback')
    def resolve_feedback(feedback_id: int, request: Request) -> dict:
        if get_current_user(request).get('role') != 'admin': raise HTTPException(403, '需要管理员权限。')
        rows = load()
        for row in rows:
            if row.get('id') == feedback_id: row['resolved'] = True; save(rows); return {'ok': True}
        raise HTTPException(404, '反馈不存在。')
    return router
