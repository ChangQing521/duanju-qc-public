"""Job execution pipeline: video / subtitle / AI / ASR orchestration."""
from __future__ import annotations

import asyncio
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from qc import db as qc_db
from qc.jobs import CancelledJobError, JobStatus, JobStoreProtocol
from qc.report import build_text_report
from qc.settings import RewriteRule, SettingsStore

if TYPE_CHECKING:
    from qc.services.asr import AsrTaskService
    from qc.services.srt_only import SrtOnlyJobService
from qc.video import check_video_specs
from qc.workers.asr import AsrWorker
from qc.asr_languages import DEFAULT_ASR_LANGUAGE
from qc.workers.runner import TaskRunner

logger = logging.getLogger(__name__)

DEFAULT_JOB_PARAMS: dict[str, object] = {
    "max_chars": 9,
    "check_specs": True,
    "resolution": "both",
    "expected_fps": 24.0,
}


class _RuntimeHost(Protocol):
    """main 模块上被本管线用到的单例（延迟导入，避免循环依赖）。"""

    jobs: JobStoreProtocol
    settings_store: SettingsStore
    _srt_only_service: SrtOnlyJobService
    _asr_tasks: AsrTaskService
    _queued_video_job_ids: set[str]
    _queued_srt_job_ids: set[str]
    # main._DynamicSemaphore：提供 async acquire()/release()/set_limit()
    _video_job_semaphore: Any
    _srt_job_semaphore: Any
    _dispatch_srt_batch: Any


def _runtime() -> _RuntimeHost:
    """Late-bound access to main-module singletons (avoids circular imports)."""
    import main

    return main


async def _start_job(
    job_id: str,
    video_path: Path | None,
    srt_text: str | None,
    script_text: str = "",
    use_ai: bool = False,
    *,
    max_chars: int = DEFAULT_JOB_PARAMS["max_chars"],
    check_specs: bool = DEFAULT_JOB_PARAMS["check_specs"],
    resolution: str = DEFAULT_JOB_PARAMS["resolution"],
    expected_fps: float = DEFAULT_JOB_PARAMS["expected_fps"],
    delete_video: bool = False,
    hotwords: list[str] | None = None,
) -> None:
    """Acquire concurrency slot, then run job in thread pool."""
    acquired = False
    try:
        await _runtime()._video_job_semaphore.acquire()
        acquired = True
        _runtime()._queued_video_job_ids.discard(job_id)
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            None,
            lambda: _run_job(
                job_id, video_path, srt_text, script_text, use_ai,
                max_chars=max_chars,
                check_specs=check_specs,
                resolution=resolution,
                expected_fps=expected_fps,
                delete_video=delete_video,
                hotwords=hotwords,
            ),
        )
    finally:
        # 只在真正 acquire 成功后才 release，防止信号量被撑大
        if acquired:
            _runtime()._video_job_semaphore.release()


def _wait_with_cancel(futures, cancel_event, timeout=0.5):
    """Wait for futures, cancelling still-pending ones when cancel is requested."""
    from concurrent.futures import wait, FIRST_COMPLETED
    done, not_done = wait(futures, timeout=timeout, return_when=FIRST_COMPLETED)
    if cancel_event.is_set():
        for future in not_done:
            future.cancel()
    return done, not_done


def _run_job(
    job_id: str,
    video_path: Path | None,
    srt_text: str | None,
    script_text: str = "",
    use_ai: bool = False,
    *,
    max_chars: int = DEFAULT_JOB_PARAMS["max_chars"],
    check_specs: bool = DEFAULT_JOB_PARAMS["check_specs"],
    resolution: str = DEFAULT_JOB_PARAMS["resolution"],
    expected_fps: float = DEFAULT_JOB_PARAMS["expected_fps"],
    delete_video: bool = True,
    hotwords: list[str] | None = None,
) -> None:
    _runtime().jobs.start(job_id)
    cancel_event = _runtime().jobs.get_cancel_event(job_id)
    result: dict[str, object] = {
        "summary": {},
        "video_specs": None,
        "video_spec_issues": [],
                "subtitle_length_violations": [],
        "corrected_srt": "",
        "subtitle_qc": None,
    }

    try:
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = {}
            if video_path is not None:
                futures[executor.submit(_run_video_step, job_id, video_path, cancel_event, check_specs=check_specs, resolution=resolution, expected_fps=expected_fps)] = "video"
            if srt_text is not None:
                futures[executor.submit(_run_subtitle_step, job_id, srt_text, max_chars)] = "subtitle"
            if srt_text is not None and use_ai:
                futures[executor.submit(_run_ai_subtitle_step_with_hotwords, job_id, srt_text, script_text, hotwords, max_chars=max_chars)] = "ai_subtitle"

            if cancel_event.is_set():
                raise CancelledJobError()

            pending = set(futures.keys())
            while pending:
                if cancel_event.is_set():
                    raise CancelledJobError()
                done, pending_next = _wait_with_cancel(pending, cancel_event, timeout=0.5)
                for future in done:
                    try:
                        value = future.result()
                    except CancelledJobError:
                        raise
                    result.update(value)
                pending = pending_next

        if cancel_event.is_set() or _runtime().jobs.is_cancelled(job_id):
            raise CancelledJobError()

        subtitle_qc = result.get("subtitle_qc") or {}
        qc_diagnostics = subtitle_qc.get("diagnostics") or {}
        qc_subtitles = subtitle_qc.get("subtitles") or []
        qc_corrections = subtitle_qc.get("corrections") or []
        result["summary"] = {
            "video_spec_issues": len(result["video_spec_issues"]),
                        "subtitle_length_violations": len(result["subtitle_length_violations"]),
            "subtitle_count": result.get("subtitle_count", 0),
            "subtitle_qc_corrections": len(qc_corrections),
            "subtitle_qc_status": subtitle_qc.get("status"),
            "subtitle_qc_needs_review": len(qc_diagnostics.get("needs_review") or []),
            "subtitle_qc_subtitles": len(qc_subtitles),
        }
        result.pop("subtitle_count", None)
        _runtime().jobs.complete(job_id, result)
    except CancelledJobError:
        _runtime().jobs.cancel(job_id)
    except Exception as exc:
        _runtime().jobs.fail(job_id, str(exc))
    finally:
        if delete_video and video_path is not None:
            video_path.unlink(missing_ok=True)


def _run_video_step(job_id: str, video_path: Path, cancel_event=None, *, check_specs: bool = DEFAULT_JOB_PARAMS["check_specs"], resolution: str = DEFAULT_JOB_PARAMS["resolution"], expected_fps: float = DEFAULT_JOB_PARAMS["expected_fps"]) -> dict[str, object]:
    _runtime().jobs.update_step(
        job_id,
        "视频画面检测",
        status=JobStatus.RUNNING,
        progress=0.05,
        eta_seconds=None,
    )

    # 根据 resolution 参数决定有效分辨率
    res_map = {
        "portrait": [(1080, 1920)],
        "landscape": [(1920, 1080)],
        "both": [(1080, 1920), (1920, 1080)],
    }
    valid_resolutions = res_map.get(resolution, [(1080, 1920), (1920, 1080)])

    if check_specs:
        specs = check_video_specs(video_path, expected_fps=expected_fps, valid_resolutions=valid_resolutions)
    else:
        # 跳过规格检测，只读取基本参数
        from qc.video import _get_cv2
        cv2 = _get_cv2()
        cap = cv2.VideoCapture(str(video_path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        cap.release()
        specs = {"fps": round(fps, 2), "width": w, "height": h, "valid_resolutions": valid_resolutions, "issues": [], "pass": True, "skipped": True}

    if cancel_event and cancel_event.is_set():
        raise CancelledJobError()
    _runtime().jobs.update_step(
        job_id,
        "视频画面检测",
        status=JobStatus.COMPLETED,
        progress=1.0,
        eta_seconds=0,
    )
    return {
        "video_specs": specs,
        "video_spec_issues": specs["issues"],
    }


def _run_subtitle_step(job_id: str, srt_text: str, max_chars: int = DEFAULT_JOB_PARAMS["max_chars"]) -> dict[str, object]:
    _runtime().jobs.update_step(
        job_id,
        "字幕校对",
        status=JobStatus.RUNNING,
        progress=0.5,
        eta_seconds=None,
    )
    report = build_text_report(srt_text, max_chars=max_chars)
    _runtime().jobs.update_step(
        job_id,
        "字幕校对",
        status=JobStatus.COMPLETED,
        progress=1.0,
        eta_seconds=None,
    )
    return {
        "subtitle_count": report["summary"]["subtitle_count"],
        "subtitle_length_violations": report["subtitle_length_violations"],
    }


def _run_ai_subtitle_step(job_id: str, srt_text: str, script_text: str, max_chars: int = DEFAULT_JOB_PARAMS["max_chars"]) -> dict[str, object]:
    """AI字幕校对步骤（兼容旧接口）"""
    return _run_ai_subtitle_step_with_hotwords(job_id, srt_text, script_text, None, max_chars=max_chars)


def _run_ai_subtitle_step_with_hotwords(
    job_id: str,
    srt_text: str,
    script_text: str,
    hotwords: list[str] | None = None,
    max_chars: int = DEFAULT_JOB_PARAMS["max_chars"],
) -> dict[str, object]:
    """AI字幕校对步骤（支持热词检测，使用 Agent v2 结果契约）"""
    _runtime().jobs.update_step(
        job_id,
        "AI 字幕校对",
        status=JobStatus.RUNNING,
        progress=0.2,
        message="正在准备 AI 校对流程",
        eta_seconds=None,
    )

    # 确保hotwords是列表或None
    if hotwords is None:
        hotwords = []

    # 定义确认回调函数
    def confirmation_callback(task_id: str, confirmation_type: str, data: dict) -> bool:
        """请求用户确认是否重试AI调用"""
        # 请求用户确认
        _runtime().jobs.request_confirmation(job_id, confirmation_type, data)
        # 等待用户确认（最多等待5分钟）
        return _runtime().jobs.wait_for_confirmation(job_id, timeout=300)

    # 使用Agent架构
    def _make_report(qc_result: dict) -> dict[str, object]:
        return {"subtitle_qc": qc_result, "corrected_srt": qc_result.get("corrected_srt", "")}

    def report_progress(fraction: float, message: str) -> None:
        labels = (
            ("开始 hotword_extractor", "正在从剧本提取热词和专名"),
            ("完成 hotword_extractor", "剧本热词提取完成"),
            ("开始 basic", "正在检查字幕长度、格式和热词"),
            ("完成 basic", "基础规则检查完成"),
        )
        display_message = next(
            (label for prefix, label in labels if str(message).startswith(prefix)),
            str(message or "正在执行 AI 校对"),
        )
        if display_message == "开始分析":
            display_message = "正在解析字幕并准备校对"
        elif display_message == "规则分析完成":
            display_message = "基础分析完成，语义校对和断句建议并行处理中"
        elif display_message == "提案完成":
            display_message = "语义校对和断句建议已返回"
        elif display_message == "验证完成":
            display_message = "校验完成，正在整理最终字幕"
        elif display_message.startswith("断句重试"):
            retry_number = display_message.partition("#")[2].strip()
            display_message = "正在重新优化超长字幕" + (f"（第 {retry_number} 轮）" if retry_number else "")
        elif display_message.startswith("完成："):
            display_message = "AI 分析完成，正在整理结果"

        normalized = max(0.0, min(1.0, float(fraction)))
        _runtime().jobs.update_step(
            job_id,
            "AI 字幕校对",
            status=JobStatus.RUNNING,
            progress=0.2 + normalized * 0.78,
            message=display_message,
            eta_seconds=None,
        )

    def _proofread(use_ai: bool, callback=None) -> dict:
        from qc.agents.integration import get_service
        try:
            service = get_service(confirmation_callback=callback) if callback else get_service()
        except TypeError:
            service = get_service()
        kwargs = dict(
            srt_text=srt_text,
            script_text=script_text,
            max_chars=max_chars,
            hotwords=hotwords or None,
            use_ai=use_ai,
            rewrite_rules=_runtime().settings_store.load_rewrite_rules(),
            progress_callback=report_progress if use_ai else None,
        )
        return service.proofread(**kwargs)

    try:
        qc_result = _proofread(use_ai=True, callback=confirmation_callback)
        report = _make_report(qc_result)
    except Exception as exc:
        logger.warning(f"Agent v2 失败，降级到规则校对: {exc}")
        report_progress(0.9, "AI 服务暂不可用，正在使用规则校对生成结果")
        qc_result = _proofread(use_ai=False)
        qc_result.setdefault("diagnostics", {}).setdefault("warnings", []).append(str(exc))
        qc_result["status"] = "partial"
        report = _make_report(qc_result)

    qc_status = str(qc_result.get("status") or "success")
    completion_message = (
        "校对完成，部分字幕需要人工复核"
        if qc_status == "partial"
        else "校对完成，AI 流程未能生成结果"
        if qc_status == "failed"
        else "AI 校对流程完成"
    )
    _runtime().jobs.update_step(
        job_id,
        "AI 字幕校对",
        status=JobStatus.COMPLETED,
        progress=1.0,
        message=completion_message,
        eta_seconds=None,
    )
    return report


async def _start_srt_only_job(
    job_id: str,
    srt_text: str,
    script_text: str = "",
    use_ai: bool = False,
    *,
    max_chars: int = DEFAULT_JOB_PARAMS["max_chars"],
) -> None:
    """SRT-only任务重试：在信号量控制下运行。"""
    try:
        await TaskRunner(_runtime()._srt_job_semaphore, _runtime()._queued_srt_job_ids).run_sync(
            job_id,
            lambda: _run_srt_only_job(job_id, srt_text, script_text, use_ai, max_chars=max_chars),
        )
    finally:
        job = _runtime().jobs.get(job_id)
        if job is not None and job.status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
            item_status = {
                JobStatus.COMPLETED: "completed",
                JobStatus.FAILED: "failed",
                JobStatus.CANCELLED: "cancelled",
            }[job.status]
            batch = qc_db.finish_srt_batch_item_for_job(job_id, item_status, job.error or "")
            if batch is not None and batch["status"] != "completed":
                await _runtime()._dispatch_srt_batch(str(batch["id"]))


def _run_srt_only_job(
    job_id: str,
    srt_text: str,
    script_text: str = "",
    use_ai: bool = False,
    *,
    max_chars: int = DEFAULT_JOB_PARAMS["max_chars"],
    hotwords: list[str] | None = None,
) -> None:
    _runtime()._srt_only_service.run(
        job_id, srt_text, script_text, use_ai,
        max_chars=max_chars, hotwords=hotwords,
    )


async def _start_asr_job(
    job_id: str,
    video_path: Path,
    use_ai: bool = False,
    script_text: str = "",
    hotwords: str = "",
    max_chars: int = DEFAULT_JOB_PARAMS["max_chars"],
    language: str = DEFAULT_ASR_LANGUAGE,
) -> None:
    """语音识别任务：在信号量控制下运行。"""
    runtime = _runtime()
    await AsrWorker(runtime._srt_job_semaphore, runtime._queued_srt_job_ids, _run_asr_job).run(
        job_id, video_path, use_ai, script_text, hotwords, max_chars, language,
    )


def _asr_timecode(milliseconds: int) -> str:
    hours, remainder = divmod(max(0, int(milliseconds)), 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, milliseconds = divmod(remainder, 1_000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def _anchor_draft_srt(anchors: list[dict[str, object]]) -> str:
    """Expose each ASR VAD window as one temporary, stable subtitle cue."""
    blocks = []
    for index, anchor in enumerate(anchors, 1):
        start = int(anchor.get("start_ms") or 0)
        end = int(anchor.get("end_ms") or start + 1)
        text = str(anchor.get("text") or "").strip()
        if text:
            blocks.append(f"{index}\n{_asr_timecode(start)} --> {_asr_timecode(max(end, start + 1))}\n{text}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _script_hotwords(script_text: str) -> list[str]:
    """Extract deterministic speaker names for ASR correction without another AI call."""
    hotwords: set[str] = set()
    for raw_line in script_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("人物："):
            values = re.split(r"[、，,/／\s]+", line.removeprefix("人物："))
        elif "：" in line and not line.startswith(("△", "【")):
            values = [line.split("：", 1)[0]]
        else:
            continue
        for value in values:
            name = re.sub(r"[（(].*?[）)]", "", value).replace("os", "").replace("VO", "").strip()
            if 2 <= len(name) <= 8 and re.fullmatch(r"[\u4e00-\u9fff]+", name):
                hotwords.add(name)
    return sorted(hotwords, key=lambda item: (-len(item), item))


def _asr_protected_terms(script_text: str, hotwords: str, *, use_ai: bool = False) -> list[str]:
    """Collect the words that the final subtitle planner must never split.

    The UI normally sends Agent-extracted terms. Direct API callers may omit
    that preparatory request, so AI mode performs the same extraction once as
    a backend fallback. Speaker names are always derived deterministically.
    """
    explicit = [
        item.strip()
        for item in re.split(r"[\s,，、;；]+", hotwords or "")
        if item.strip()
    ]
    terms = list(dict.fromkeys([*explicit, *_script_hotwords(script_text)]))
    if use_ai and script_text.strip() and not explicit:
        try:
            from qc.agents.integration import get_service

            terms = list(dict.fromkeys([*terms, *get_service().extract_hotwords(script_text)]))
        except Exception as error:
            logger.warning("ASR boundary-term extraction failed; using deterministic terms: %s", error)
    return [term for term in terms if 2 <= len(term) <= 9]


def _is_safe_anchor_correction(original: str, candidate: str) -> bool:
    """Reject rewrites that can silently drop a spoken VAD window.

    Script-aware correction is meant for ASR errors such as homophones and
    names, not for replacing a recogniser transcript with a shortened script
    paraphrase. Short cues remain permissive; longer cues must retain both
    most of their characters and enough of their original sequence.
    """
    source = re.sub(r"\s+", "", original)
    revised = re.sub(r"\s+", "", candidate)
    if not source or not revised:
        return False
    if len(source) < 8:
        return True
    if len(revised) < len(source) * 0.75:
        return False
    return SequenceMatcher(None, source, revised, autojunk=False).ratio() >= 0.60


def _proofread_recognition_anchors(
    anchors: list[dict[str, object]],
    script_text: str,
    *,
    rewrite_rules: list[RewriteRule],
    hotwords: list[str] | None = None,
) -> tuple[list[dict[str, object]], dict[str, object], list[int]]:
    """Correct VAD cues while preserving one independently alignable audio window each.

    The normal subtitle proofreader is deliberately given a very high temporary
    line limit here. The final 9-character layout happens after forced
    alignment, so the Agent can correct names and wording without splitting or
    merging VAD windows. Any cue whose identity cannot be preserved falls back
    to its fresh ASR text only; other safe corrections remain usable.
    """
    from qc.agents.integration import get_service
    from qc.subtitle import strip_subtitle_markup

    draft_srt = _anchor_draft_srt(anchors)
    if not draft_srt:
        raise RuntimeError("ASR 语音片段为空，无法进行剧本文本校对")
    proofreading_hotwords = list(dict.fromkeys([*(hotwords or []), *_script_hotwords(script_text)]))
    result = get_service().proofread(
        srt_text=draft_srt,
        script_text=script_text,
        max_chars=10_000,
        hotwords=proofreading_hotwords,
        use_ai=True,
        rewrite_rules=rewrite_rules,
    )


    if result.get("status") == "failed":
        raise RuntimeError((result.get("error") or {}).get("message") or "剧本文本校对失败")

    candidates: dict[int, str] = {}
    duplicate_indexes: set[int] = set()
    for item in result.get("subtitles") or []:
        try:
            source_index = int(item.get("source_subtitle_index"))
        except (TypeError, ValueError):
            continue
        text = strip_subtitle_markup(str(item.get("text") or "")).strip()
        if not text:
            continue
        if source_index in candidates:
            duplicate_indexes.add(source_index)
            continue
        candidates[source_index] = text

    corrected: list[dict[str, object]] = []
    fallback_indexes: list[int] = []
    for index, anchor in enumerate(anchors, 1):
        candidate = candidates.get(index)
        original = str(anchor.get("text") or "")
        if not candidate or index in duplicate_indexes or not _is_safe_anchor_correction(original, candidate):
            corrected.append(dict(anchor))
            fallback_indexes.append(index)
            continue
        corrected.append({**anchor, "text": candidate})
    return corrected, result, fallback_indexes


def _script_dialogue_for_matching(script_text: str) -> str:
    """Return dialogue only, so scene directions never become ASR targets."""
    dialogue: list[str] = []
    for raw_line in script_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("△", "第", "人物：")) or "：" not in line:
            continue
        dialogue.append(line.split("：", 1)[1])
    return "".join(char for char in "".join(dialogue) if char.isalnum() or "\u4e00" <= char <= "\u9fff")


def _script_punctuation_break_hints(anchors: list[dict[str, object]], script_text: str) -> set[int]:
    """Map only reliably matched script punctuation onto ASR character offsets."""
    reference_chars: list[str] = []
    reference_breaks: set[int] = set()
    punctuation = set("，。！？、；：,.!?;:")
    for raw_line in script_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("△", "第", "人物：")) or "：" not in line:
            continue
        for char in line.split("：", 1)[1]:
            if char in punctuation:
                if reference_chars:
                    reference_breaks.add(len(reference_chars))
            elif char.isalnum() or "\u4e00" <= char <= "\u9fff":
                reference_chars.append(char)
    source = "".join(str(anchor.get("text") or "") for anchor in anchors)
    source_chars = [(position, char) for position, char in enumerate(source) if char.isalnum() or "\u4e00" <= char <= "\u9fff"]
    if not reference_chars or not reference_breaks or not source_chars:
        return set()
    mapping: dict[int, int] = {}
    for tag, i1, i2, j1, _j2 in SequenceMatcher(None, "".join(reference_chars), "".join(char for _, char in source_chars), autojunk=False).get_opcodes():
        if tag == "equal":
            mapping.update({i1 + offset: j1 + offset for offset in range(i2 - i1)})
    hints: set[int] = set()
    for boundary in reference_breaks:
        previous, following = mapping.get(boundary - 1), mapping.get(boundary)
        if previous is None or (following is not None and following != previous + 1):
            continue
        hint = source_chars[previous][0] + 1
        if 0 < hint < len(source):
            hints.add(hint)
    return hints


def _script_consistency_filter(
    anchors: list[dict[str, object]], script_text: str, *, max_unscripted_chars: int = 10,
) -> tuple[list[dict[str, object]], dict[str, int]]:
    """Make only small, script-backed repairs before forced alignment.

    ASR commonly preserves isolated fillers and repeated interjections that are
    absent from the production script. This filter only deletes a contiguous,
    unmatched run of at most ten characters, and only repairs one- or
    two-character substitutions. Every operation must stay inside one VAD
    anchor, so the following forced alignment retains a reliable audio window.
    """
    reference = _script_dialogue_for_matching(script_text)
    source = "".join(str(anchor.get("text") or "") for anchor in anchors)
    if not reference or not source:
        return [dict(anchor) for anchor in anchors], {"deleted_chars": 0, "replaced_chars": 0}

    match_chars: list[str] = []
    source_positions: list[int] = []
    for position, char in enumerate(source):
        if char.isalnum() or "\u4e00" <= char <= "\u9fff":
            match_chars.append(char)
            source_positions.append(position)
    if not match_chars:
        return [dict(anchor) for anchor in anchors], {"deleted_chars": 0, "replaced_chars": 0}

    anchor_starts: list[int] = []
    cursor = 0
    for anchor in anchors:
        anchor_starts.append(cursor)
        cursor += len(str(anchor.get("text") or ""))

    def anchor_for_range(start: int, end: int) -> tuple[int, int, int] | None:
        for index, anchor_start in enumerate(anchor_starts):
            anchor_end = anchor_start + len(str(anchors[index].get("text") or ""))
            if anchor_start <= start and end <= anchor_end:
                return index, start - anchor_start, end - anchor_start
        return None

    operations: dict[int, list[tuple[int, int, str]]] = {}
    deleted_chars = 0
    replaced_chars = 0
    matcher = SequenceMatcher(None, reference, "".join(match_chars), autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "insert" and 0 < j2 - j1 <= max_unscripted_chars:
            replacement = ""
        elif tag == "replace" and 0 < i2 - i1 == j2 - j1 <= 2:
            replacement = reference[i1:i2]
        else:
            continue
        start = source_positions[j1]
        end = source_positions[j2 - 1] + 1
        target = anchor_for_range(start, end)
        if target is None:
            continue
        anchor_index, local_start, local_end = target
        operations.setdefault(anchor_index, []).append((local_start, local_end, replacement))
        if replacement:
            replaced_chars += local_end - local_start
        else:
            deleted_chars += local_end - local_start

    filtered = [dict(anchor) for anchor in anchors]
    for anchor_index, edits in operations.items():
        text = str(filtered[anchor_index].get("text") or "")
        for start, end, replacement in sorted(edits, reverse=True):
            text = text[:start] + replacement + text[end:]
        if text:
            filtered[anchor_index]["text"] = text
    return filtered, {"deleted_chars": deleted_chars, "replaced_chars": replaced_chars}


def _run_asr_job(
    job_id: str,
    video_path: Path,
    use_ai: bool = False,
    script_text: str = "",
    hotwords: str = "",
    max_chars: int = DEFAULT_JOB_PARAMS["max_chars"],
    language: str = DEFAULT_ASR_LANGUAGE,
) -> None:
    _runtime()._asr_tasks.run(job_id, video_path, use_ai, script_text, hotwords, max_chars, language=language)


def _analyze_asr_word_boundaries(text: str):
    # Lazy import keeps API startup fast; HanLP itself is loaded once, on the
    # first subtitle layout, and remains on CPU.
    from qc.chinese_boundary import analyze_chinese_boundaries

    return analyze_chinese_boundaries(text)
