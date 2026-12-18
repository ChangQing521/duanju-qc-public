"""ASR task orchestration, isolated from the HTTP compatibility module."""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Callable

from qc.asr_languages import DEFAULT_ASR_LANGUAGE
from qc.jobs import CancelledJobError, JobStoreProtocol
from qc.settings import SettingsStore


class AsrTaskService:
    def __init__(
        self,
        *,
        jobs: JobStoreProtocol,
        running_status: str,
        completed_status: str,
        settings_store: SettingsStore,
        proofread_anchors: Callable[..., tuple[list[dict[str, object]], dict[str, object], list[int]]],
        script_filter: Callable[..., tuple[list[dict[str, object]], dict[str, int]]],
        break_hints: Callable[..., set[int]],
        logger: logging.Logger,
        protected_terms: Callable[..., list[str]] | None = None,
        boundary_analyzer: Callable[[str], Any] | None = None,
    ) -> None:
        self.jobs = jobs
        self.running_status = running_status
        self.completed_status = completed_status
        self.settings_store = settings_store
        self.proofread_anchors = proofread_anchors
        self.script_filter = script_filter
        self.break_hints = break_hints
        self.logger = logger
        self.protected_terms = protected_terms
        self.boundary_analyzer = boundary_analyzer

    def run(self, job_id: str, video_path: Path, use_ai: bool = False, script_text: str = "", hotwords: str = "", max_chars: int = 9, *, language: str = DEFAULT_ASR_LANGUAGE) -> None:
        from qc.asr import (
            ASR_MODEL_ID,
            align,
            extract_audio,
            layout_subtitles,
            recognize,
            sanitize_subtitle_segments,
            segments_to_srt,
        )
        from qc.subtitle import find_line_length_violations, parse_srt

        self.jobs.start(job_id)
        cancel_event = self.jobs.get_cancel_event(job_id)
        audio_path: Path | None = None

        def update_progress(step_name: str, progress: float) -> None:
            if cancel_event.is_set():
                raise CancelledJobError()
            self.jobs.update_step(job_id, step_name, status=self.running_status, progress=progress)

        try:
            self.jobs.update_step(job_id, "音频提取", status=self.running_status, progress=0.1)
            if cancel_event.is_set(): raise CancelledJobError()
            audio_path = Path(extract_audio(video_path))
            self.jobs.update_step(job_id, "音频提取", status=self.completed_status, progress=1.0, eta_seconds=0)

            self.jobs.update_step(job_id, "Qwen3 语音识别", status=self.running_status, progress=0.1, eta_seconds=None)
            recognition = recognize(
                audio_path, language=language,
                progress_callback=lambda progress, _message: update_progress("Qwen3 语音识别", progress),
            )
            self.jobs.update_step(job_id, "Qwen3 语音识别", status=self.completed_status, progress=1.0, eta_seconds=0)

            final_text = recognition.text
            alignment_anchors = list(recognition.chunks or [])
            if self.protected_terms is not None:
                layout_terms = self.protected_terms(script_text, hotwords, use_ai=use_ai)
            else:
                layout_terms = [
                    item for item in re.split(r"[\s,，、;；]+", hotwords.strip()) if item
                ]
            subtitle_qc = None
            ai_resolution_error = ""
            ai_fallback_indexes: list[int] = []
            script_filter_summary = {"deleted_chars": 0, "replaced_chars": 0}
            script_break_hints: set[int] = set()
            if use_ai and script_text:
                self.jobs.update_step(job_id, "Agent 文本裁决", status=self.running_status, progress=0.1, eta_seconds=None)
                if cancel_event.is_set(): raise CancelledJobError()
                settings = self.settings_store.load_deepseek()
                if settings.configured:
                    try:
                        corrected_anchors, subtitle_qc, ai_fallback_indexes = self.proofread_anchors(
                            alignment_anchors,
                            script_text,
                            rewrite_rules=self.settings_store.load_rewrite_rules(),
                            hotwords=layout_terms,
                        )
                        alignment_anchors = corrected_anchors
                        final_text = "".join(str(item["text"]) for item in corrected_anchors)
                    except Exception as error:
                        ai_resolution_error = str(error)
                        self.logger.warning("Script-aware ASR correction failed; retaining fresh ASR text: %s", error)
                alignment_anchors, script_filter_summary = self.script_filter(alignment_anchors, script_text)
                final_text = "".join(str(item["text"]) for item in alignment_anchors)
                script_break_hints = self.break_hints(alignment_anchors, script_text)
                self.jobs.update_step(job_id, "Agent 文本裁决", status=self.completed_status, progress=1.0, eta_seconds=0)

            self.jobs.update_step(job_id, "强制对齐", status=self.running_status, progress=0.1, eta_seconds=None)
            aligned_chars = align(
                audio_path, final_text, anchors=alignment_anchors, language=language,
                progress_callback=lambda progress, _message: update_progress("强制对齐", progress),
            )
            self.jobs.update_step(job_id, "强制对齐", status=self.completed_status, progress=1.0, eta_seconds=0)

            self.jobs.update_step(job_id, "字幕编排", status=self.running_status, progress=0.1, eta_seconds=None)
            aligned_text = "".join(str(item["char"]) for item in aligned_chars)
            boundary_analysis = None
            boundary_summary: dict[str, object] = {
                "provider": "jieba",
                "model": "legacy-layout-fallback",
                "degraded": True,
                "error": "boundary analyzer is not configured",
                "token_count": 0,
                "protected_span_count": 0,
            }
            if language != DEFAULT_ASR_LANGUAGE:
                boundary_summary.update(provider="qwen3-forced-aligner", model="word-timestamps", degraded=False, error="")
            elif self.boundary_analyzer is not None:
                try:
                    boundary_analysis = self.boundary_analyzer(aligned_text)
                    boundary_summary = dict(boundary_analysis.summary())
                except Exception as error:
                    boundary_summary["error"] = str(error)
                    self.logger.warning("Chinese boundary model failed; using layout fallback: %s", error)
            segments = layout_subtitles(
                aligned_chars,
                max_chars=max_chars,
                protected_terms=layout_terms,
                preferred_breaks=script_break_hints,
                boundary_analysis=boundary_analysis,
                language=language,
                max_cps=8.0 if language in {DEFAULT_ASR_LANGUAGE, "Cantonese", "Japanese"} else 17.0,
            )
            if not segments: raise RuntimeError("Forced alignment did not produce usable subtitles.")
            output_segments = sanitize_subtitle_segments(segments, language=language)
            if not output_segments:
                raise RuntimeError("Forced alignment produced no subtitle text after punctuation filtering.")
            raw_srt = segments_to_srt(output_segments, language=language)
            self.jobs.update_step(job_id, "字幕编排", status=self.completed_status, progress=1.0, eta_seconds=0)

            subtitle_violations = find_line_length_violations(parse_srt(raw_srt), max_chars=max_chars)
            self.jobs.complete(job_id, {
                "summary": {"segment_count": len(output_segments), "ai_issues": len((subtitle_qc or {}).get("corrections") or []), "subtitle_length_violations": len(subtitle_violations), "ai_resolution_fallback": bool(ai_resolution_error), "ai_anchor_fallbacks": len(ai_fallback_indexes), "script_filter": script_filter_summary, "script_break_hints": len(script_break_hints), "protected_terms": len(layout_terms), "word_boundary": boundary_summary},
                "segments": output_segments, "aligned_chars": aligned_chars, "raw_srt": raw_srt, "corrected_srt": raw_srt,
                "subtitle_qc": subtitle_qc, "ai_resolution_error": ai_resolution_error, "ai_anchor_fallback_indexes": ai_fallback_indexes, "subtitle_length_violations": subtitle_violations,
                "asr": {"provider": "qwen3-asr", "model": Path(ASR_MODEL_ID).name, "language": recognition.language, "requested_language": language},
                "alignment": {"provider": "qwen3-forced-aligner", "model": "Qwen3-ForcedAligner-0.6B", "char_count": len(aligned_chars)},
            })
        except CancelledJobError:
            self.jobs.cancel(job_id)
        except Exception as error:
            self.jobs.fail(job_id, str(error))
        finally:
            # 只清理临时文件；已归档到 JOB_VIDEO_DIR 的源视频保留以便预览/重试
            # （临时上传文件由调用方负责清理）
            if audio_path is not None:
                audio_path.unlink(missing_ok=True)
