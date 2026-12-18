from __future__ import annotations

from pathlib import Path

from .deepseek import DeepSeekClient
from .settings import DeepSeekSettings, RewriteRule
from .subtitle import effective_char_count, find_line_length_violations, parse_srt
from .srt_writer import (
    MAX_SUBTITLE_CHARS,
    SubtitleCorrection,
    apply_sensitive_rewrites,
    build_corrected_srt,
    normalize_subtitle_output,
    strip_subtitle_markup,
)
def build_text_report(srt_text: str, max_chars: int = 9) -> dict[str, object]:
    entries = parse_srt(srt_text)
    subtitle_violations = find_line_length_violations(entries, max_chars=max_chars)

    return {
        "summary": {
            "subtitle_count": len(entries),
            "subtitle_length_violations": len(subtitle_violations),
        },
        "subtitle_length_violations": subtitle_violations,
    }


def build_full_report(video_path: str | Path, srt_text: str) -> dict[str, object]:
    text_report = build_text_report(srt_text)
    black_segments: list[dict[str, object]] = []

    return {
        "summary": {
            **text_report["summary"],
            "black_segments": len(black_segments),
        },
        "black_segments": black_segments,
        "subtitle_length_violations": text_report["subtitle_length_violations"],
    }


def _clean_segment(text: str) -> str:
    """去掉标点和空格，返回纯文字。"""
    return strip_subtitle_markup(text).replace(" ", "").replace("　", "")


def _validate_and_resplit(
    corrections: dict[int, SubtitleCorrection],
    *,
    settings: DeepSeekSettings,
    client: DeepSeekClient,
) -> None:
    """检查 AI 返回的每段：去标点后超 9 字的，发回 AI 重新断句。"""
    to_resplit: list[str] = []
    for correction in corrections.values():
        for seg in correction.corrected_segments:
            cleaned = _clean_segment(seg)
            if cleaned and effective_char_count(cleaned) > MAX_SUBTITLE_CHARS:
                to_resplit.append(seg)

    if not to_resplit:
        return

    try:
        new_segments = client.resplit_segments(settings=settings, segments=to_resplit)
    except Exception:
        return  # AI 重断失败就不改原结果，走后续兜底标记

    # 按顺序把 AI 返回的新段落分回每个原段
    # 策略：每个原段分配到的新段，累计字数 >= 原段字数时切分到下一个原段
    resplit_map: dict[str, list[str]] = {}
    idx = 0
    for old_seg in to_resplit:
        old_count = effective_char_count(old_seg)
        group: list[str] = []
        char_sum = 0
        while idx < len(new_segments) and char_sum < old_count:
            group.append(new_segments[idx])
            char_sum += effective_char_count(new_segments[idx])
            idx += 1
        if group:
            resplit_map[old_seg] = group

    for correction in corrections.values():
        new_list: list[str] = []
        for seg in correction.corrected_segments:
            if seg in resplit_map:
                new_list.extend(resplit_map[seg])
            else:
                new_list.append(seg)
        correction.corrected_segments.clear()
        correction.corrected_segments.extend(new_list)


def build_ai_subtitle_report(
    srt_text: str,
    *,
    script_text: str,
    settings: DeepSeekSettings,
    ai_client: DeepSeekClient | None = None,
    batch_size: int = 25,
    rewrite_rules: list[RewriteRule] | None = None,
) -> dict[str, object]:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    entries = parse_srt(srt_text)
    client = ai_client or DeepSeekClient()
    corrections: dict[int, SubtitleCorrection] = {}
    ai_issues: list[dict[str, object]] = []

    # 按批次拆分，多批次并行请求 AI（受限于 API 并发）
    batches = [
        entries[start : start + batch_size]
        for start in range(0, len(entries), batch_size)
    ]

    if len(batches) <= 1:
        # 单批次直接串行，无需线程池开销
        for batch in batches:
            result = client.proofread_batch(settings=settings, script_text=script_text, entries=batch)
            corrections.update(result.corrections)
            ai_issues.extend(result.errors)
    else:
        # 多批次并行：最多 20 个并发请求
        max_ai_workers = min(len(batches), 20)
        with ThreadPoolExecutor(max_workers=max_ai_workers) as pool:
            future_to_idx = {
                pool.submit(client.proofread_batch, settings=settings, script_text=script_text, entries=batch): i
                for i, batch in enumerate(batches)
            }
            # 按完成顺序收集，保持批次索引顺序不影响最终结果
            for future in as_completed(future_to_idx):
                result = future.result()
                corrections.update(result.corrections)
                ai_issues.extend(result.errors)

    # 校验 AI 输出：去标点后超 9 字的发回重断
    _validate_and_resplit(corrections, settings=settings, client=client)

    for correction in corrections.values():
        sensitive_segments = [
            apply_sensitive_rewrites(segment, rewrite_rules=rewrite_rules) for segment in correction.corrected_segments
        ]
        normalized_segments = [
            normalize_subtitle_output(segment, rewrite_rules=rewrite_rules) for segment in correction.corrected_segments
        ]
        issue_types = list(correction.issue_types)
        if sensitive_segments != correction.corrected_segments and "rewrite_rule" not in issue_types:
            issue_types.append("rewrite_rule")
        ai_issues.append(
            {
                "subtitle_index": correction.subtitle_index,
                "issue_types": issue_types,
                "original_text": correction.original_text,
                "corrected_segments": normalized_segments,
                "reason": correction.reason,
                "split_count": len(normalized_segments),
            }
        )

    existing_issue_indexes = {item.get("subtitle_index") for item in ai_issues}
    for entry in entries:
        original_segments = corrections.get(entry.index).corrected_segments if entry.index in corrections else [entry.text]
        sensitive_segments = [apply_sensitive_rewrites(segment, rewrite_rules=rewrite_rules) for segment in original_segments]
        normalized_segments = [normalize_subtitle_output(segment, rewrite_rules=rewrite_rules) for segment in original_segments]
        if sensitive_segments != original_segments and entry.index not in existing_issue_indexes:
            ai_issues.append(
                {
                    "subtitle_index": entry.index,
                    "issue_types": ["rewrite_rule"],
                    "original_text": entry.text,
                    "corrected_segments": normalized_segments,
                    "reason": "字幕替换规则：按设置中的替换规则处理。",
                    "split_count": len(normalized_segments),
                }
            )

    corrected = build_corrected_srt(entries, corrections, rewrite_rules=rewrite_rules)
    _append_normalized_length_issues(ai_issues, corrected.subtitles)
    return {
        "ai_subtitle_issues": sorted(
            ai_issues,
            key=lambda item: (item.get("subtitle_index") is None, item.get("subtitle_index") or 0),
        ),
        "corrected_subtitles": corrected.subtitles,
        "corrected_srt": corrected.srt_text,
    }


def _append_normalized_length_issues(
    ai_issues: list[dict[str, object]],
    corrected_subtitles: list[dict[str, object]],
) -> None:
    for subtitle in corrected_subtitles:
        review_flags = subtitle.get("review_flags")
        if not isinstance(review_flags, list) or "line_too_long" not in review_flags:
            continue
        ai_issues.append(
            {
                "subtitle_index": subtitle.get("source_subtitle_index"),
                "issue_types": ["line_too_long_after_normalization"],
                "original_text": "",
                "corrected_segments": [str(subtitle.get("text") or "")],
                "reason": "输出清洗后超过9个有效字，请人工复核或重新拆分。",
                "split_count": 1,
            }
        )
