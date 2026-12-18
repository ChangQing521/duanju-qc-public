# -*- coding: utf-8 -*-
"""集成流水线与并发安全测试（校对 E2E / 编排器 / 任务步骤 / 设置 / 健康 / 认证）。"""

from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from qc import auth as qc_auth
from qc.jobs import JobStore
from qc.settings import (
    DEFAULT_FEATURE_FLAGS,
    DeepSeekSettings,
    FeatureFlagsStore,
    SettingsStore,
)
from qc.subtitle import effective_char_count, parse_srt


def _unique_username(prefix: str = "tu") -> str:
    # 用户名长度限制 2-20，保持在范围内
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _make_srt(entries: list[tuple[str, str]]) -> str:
    blocks = []
    for i, (timing, text) in enumerate(entries, start=1):
        blocks.append(f"{i}\n{timing}\n{text}\n")
    return "\n".join(blocks)


OVERLONG_TIMING = "00:00:01,000 --> 00:00:04,000"
SHORT_TIMING = "00:00:05,000 --> 00:00:06,000"


# ── 1. Full proofread pipeline (E2E, use_ai=False) ──


def test_full_proofread_pipeline_no_ai_force_split():
    from qc.agents.integration import proofread_subtitle, reset_service

    reset_service()
    # 23 个有效字，超过 max_chars=9，应被强制切分为多段
    overlong = "这是一条特别特别特别长的超长字幕需要被强制切分"
    srt_text = _make_srt([
        (OVERLONG_TIMING, overlong),
        (SHORT_TIMING, "短句正常"),
    ])
    input_count = len(parse_srt(srt_text))
    assert input_count == 2
    assert effective_char_count(overlong) > 9

    result = proofread_subtitle(srt_text=srt_text, use_ai=False, max_chars=9)

    assert result["schema_version"] == "2.0"
    assert result["status"] in {"success", "partial"}
    corrected_srt = result["corrected_srt"]
    assert corrected_srt, "corrected_srt 不应为空"

    out_entries = parse_srt(corrected_srt)
    assert out_entries, "corrected_srt 必须是合法 SRT"
    # 强制切分：输出条数应多于输入条数
    assert len(out_entries) > input_count

    # 强制切分后每段有效字数不超过 max_chars
    for entry in out_entries:
        for line in entry.lines:
            assert effective_char_count(line) <= 9, f"仍超长: {line!r}"

    assert "agent_reports" in result["diagnostics"]


# ── 2. Agent orchestrator golden case (mocked AI) ──


def test_orchestrator_golden_case_mocked_ai(monkeypatch):
    from qc.agents.base_agent import AIAgent
    from qc.agents.config import AgentConfig
    from qc.agents.orchestrator import OrchestratorAgent

    def fake_call_ai(self, messages, timeout=None, task_id=None, operation="chat_completion"):
        name = getattr(self, "name", "")
        if name == "hotword_extractor":
            return json.dumps(["早已"], ensure_ascii=False)
        if name == "semantic":
            return json.dumps({
                "corrections": [{
                    "subtitle_index": 1,
                    "issue_types": ["typo"],
                    "original_text": "早以知道了",
                    "corrected_text": "早已知道了",
                    "reason": "常见错字：早以→早已",
                }],
            }, ensure_ascii=False)
        if name == "splitter":
            return json.dumps({"corrections": []}, ensure_ascii=False)
        if name == "validator":
            return json.dumps({
                "validations": [{"subtitle_index": 1, "status": "passed", "reason": "修正正确"}],
            }, ensure_ascii=False)
        return json.dumps({})

    monkeypatch.setattr(AIAgent, "call_ai", fake_call_ai)

    settings = DeepSeekSettings(
        api_key="dummy-14-unit-test",
        base_url="https://example.test/v1",
        model="test-model",
    )
    config = AgentConfig(
        enable_hotword_extractor=True,
        enable_semantic_agent=True,
        enable_splitter_agent=True,
        enable_validator_agent=True,
    )
    orchestrator = OrchestratorAgent(config=config, settings=settings)

    srt_text = _make_srt([
        ("00:00:01,000 --> 00:00:03,000", "早以知道了"),
        ("00:00:04,000 --> 00:00:05,000", "短句正常"),
    ])
    result = orchestrator.process(
        srt_text=srt_text,
        script_text="她早已知道了真相。",
        max_chars=9,
    )

    assert result["corrected_srt"], "corrected_srt 不应为空"
    assert result["status"] in {"success", "partial"}
    assert "agent_reports" in result["diagnostics"]
    assert result["diagnostics"]["agent_reports"], "diagnostics.agent_reports 不应为空"
    # 至少 formatter 报告应存在
    assert "formatter" in result["diagnostics"]["agent_reports"]


# ── 3. Job step concurrency ──


def test_job_step_concurrent_updates_no_lost_step():
    store = JobStore()
    step_names = [f"步骤{i:02d}" for i in range(10)]
    job = store.create(step_names, name=f"concurrent-steps-{uuid.uuid4().hex[:8]}")

    def complete_step(step_name: str) -> None:
        store.update_step(
            job.id,
            step_name,
            status="completed",
            progress=1.0,
            message=f"{step_name} done",
        )

    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(complete_step, name) for name in step_names]
        for future in futures:
            future.result()

    snapshot = store.get(job.id)
    assert snapshot is not None
    assert len(snapshot.steps) == 10
    for step in snapshot.steps:
        assert step.progress == pytest.approx(1.0), f"步骤 {step.name} 丢失或未完成: {step}"
        assert step.status == "completed"


# ── 4. Settings concurrent write ──


def test_settings_concurrent_write_neither_section_lost(tmp_path):
    settings_path = tmp_path / "settings.json"
    store = SettingsStore(settings_path)
    flags_store = FeatureFlagsStore(settings_path)

    ds = DeepSeekSettings(
        api_key="dummy-24-unit-test",
        base_url="https://example.test/v1",
        model="deepseek-chat",
    )
    flags = dict(DEFAULT_FEATURE_FLAGS)
    flags["video_detect"] = False
    flags["voice_clone"] = False

    def save_ds(_i: int) -> None:
        store.save_deepseek(ds)

    def save_flags(_i: int) -> None:
        flags_store.save(flags)

    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = []
        for i in range(5):
            futures.append(pool.submit(save_ds, i))
            futures.append(pool.submit(save_flags, i))
        for future in futures:
            future.result()

    loaded_ds = store.load_deepseek()
    loaded_flags = flags_store.load()

    # deepseek 段不能被 feature_flags 写入覆盖丢失
    assert loaded_ds.api_key == "dummy-24-unit-test"
    assert loaded_ds.base_url == "https://example.test/v1"
    assert loaded_ds.model == "deepseek-chat"
    # feature_flags 段不能被 deepseek 写入覆盖丢失
    assert loaded_flags["video_detect"] is False
    assert loaded_flags["voice_clone"] is False
    assert loaded_flags["ai_subtitle"] is True


# ── 5. Health deep endpoint ──


def test_health_deep_endpoint(client: TestClient):
    resp = client.get("/health/deep")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["status"] in {"healthy", "degraded"}
    checks = payload["checks"]
    assert isinstance(checks, dict)
    assert "ffmpeg" in checks
    assert "database" in checks
    assert isinstance(checks["ffmpeg"], dict)
    assert isinstance(checks["database"], dict)
    assert checks["database"]["ok"] is True


# ── 6. Auth flow: login → me → change password → old token revoked ──


def test_auth_flow_change_password_revokes_old_token():
    username = _unique_username("auth")
    password = "old-pass-123456"
    new_password = "new-pass-654321"
    assert qc_auth.create_user(username, password) is not None

    from main import app

    c = TestClient(app)
    try:
        # 1. login
        resp = c.post("/api/auth/login", json={"username": username, "password": password})
        assert resp.status_code == 200, resp.text
        token = resp.json()["token"]
        assert token

        # 2. get user
        resp = c.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json()["user"]["username"] == username

        # 3. change password (with old token)
        resp = c.post(
            "/api/auth/change-password",
            json={"old_password": password, "new_password": new_password},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200, resp.text

        # 4. old token revoked
        resp = c.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401, f"旧 token 应失效，实际: {resp.status_code} {resp.text}"

        # 新密码可登录，旧密码不可
        resp = c.post("/api/auth/login", json={"username": username, "password": password})
        assert resp.status_code == 401
        resp = c.post("/api/auth/login", json={"username": username, "password": new_password})
        assert resp.status_code == 200
    finally:
        qc_auth.delete_user(username)
