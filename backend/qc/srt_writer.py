from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from .settings import DEFAULT_REWRITE_RULES, RewriteRule
from .subtitle import (
    SubtitleEntry,
    clean_subtitle_text,
    effective_char_count,
    ms_to_timecode,
    strip_subtitle_markup,
    strip_subtitle_punctuation,
)


MIN_SEGMENT_DURATION_MS = 500
MAX_SUBTITLE_CHARS = 9
ARABIC_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
CHINESE_DIGITS = "零一二三四五六七八九"
SMALL_NUMBER_UNITS = ("", "十", "百", "千")
SECTION_NUMBER_UNITS = ("", "万", "亿", "兆")


@dataclass(frozen=True)
class SubtitleCorrection:
    subtitle_index: int
    issue_types: tuple[str, ...]
    original_text: str
    corrected_segments: tuple[str, ...]
    reason: str

    def __post_init__(self):
        """确保列表被转换为tuple以保证不可变性"""
        # 使用object.__setattr__来修改frozen dataclass的字段
        if isinstance(self.issue_types, list):
            object.__setattr__(self, 'issue_types', tuple(self.issue_types))
        if isinstance(self.corrected_segments, list):
            object.__setattr__(self, 'corrected_segments', tuple(self.corrected_segments))

    @classmethod
    def create(cls, subtitle_index: int, issue_types: list[str] | tuple[str, ...],
               original_text: str, corrected_segments: list[str] | tuple[str, ...], reason: str):
        """工厂方法，接受list或tuple"""
        return cls(
            subtitle_index=subtitle_index,
            issue_types=tuple(issue_types),
            original_text=original_text,
            corrected_segments=tuple(corrected_segments),
            reason=reason,
        )


@dataclass(frozen=True)
class CorrectedSrtResult:
    srt_text: str
    subtitles: list[dict[str, object]]


def build_corrected_srt(
    entries: list[SubtitleEntry],
    corrections: dict[int, SubtitleCorrection],
    *,
    rewrite_rules: list[RewriteRule] | None = None,
    max_chars: int = MAX_SUBTITLE_CHARS,
    force_split: bool = True,
) -> CorrectedSrtResult:
    output_blocks: list[str] = []
    subtitles: list[dict[str, object]] = []
    output_index = 1

    for entry in entries:
        correction = corrections.get(entry.index)
        segments = _segments_for_entry(entry, correction)
        ranges = _split_ranges(entry.start_ms, entry.end_ms, segments)
        short_split = len(segments) > 1 and (entry.end_ms - entry.start_ms) < len(segments) * MIN_SEGMENT_DURATION_MS

        for segment, (start_ms, end_ms) in zip(segments, ranges, strict=True):
            segment = normalize_subtitle_output(segment, rewrite_rules=rewrite_rules)
            # 硬性执行：去标点后仍超 9 字的，按字数强制再拆。
            # force_split=False 时保留超长段，让上层（orchestrator）的
            # 违规检查与断句重试循环能先尝试修正；超长段由下方兜底逻辑标记 line_too_long
            sub_segments = _force_split_if_long(segment, max_chars=max_chars) if force_split else [segment]
            sub_ranges = _split_ranges(start_ms, end_ms, sub_segments)

            for sub_seg, (sub_start, sub_end) in zip(sub_segments, sub_ranges, strict=True):
                review_flags: list[str] = []
                if short_split or sub_end - sub_start < MIN_SEGMENT_DURATION_MS:
                    review_flags.append("short_duration")
                # 正常流程不应出现超长，这里作为兜底标记
                if effective_char_count(sub_seg) > max_chars:
                    review_flags.append("line_too_long")

                # 最终输出严格去空格
                clean_seg = clean_subtitle_text(sub_seg).replace(" ", "").replace("\u3000", "")
                output_blocks.append(
                    f"{output_index}\n{ms_to_timecode(sub_start)} --> {ms_to_timecode(sub_end)}\n{clean_seg}\n"
                )
                subtitles.append(
                    {
                        "index": output_index,
                        "source_subtitle_index": entry.index,
                        "start_ms": sub_start,
                        "end_ms": sub_end,
                        "timecode": f"{ms_to_timecode(sub_start)} --> {ms_to_timecode(sub_end)}",
                        "text": clean_seg,
                        "review_flags": review_flags,
                    }
                )
                output_index += 1

    return CorrectedSrtResult(srt_text="\n".join(output_blocks), subtitles=subtitles)


def _segments_for_entry(
    entry: SubtitleEntry,
    correction: SubtitleCorrection | None,
) -> list[str]:
    if correction is None:
        return [entry.text]
    segments = [segment.strip() for segment in correction.corrected_segments if segment.strip()]
    return segments or [entry.text]


def _force_split_if_long(text: str, *, max_chars: int = MAX_SUBTITLE_CHARS) -> list[str]:
    """Normalize 后仍超 9 字的段，按字数强制再拆。"""
    if effective_char_count(text) <= max_chars:
        return [text]
    # 去掉所有非文字字符后按 9 字切分
    clean = strip_subtitle_markup(text)
    result: list[str] = []
    buf = ""
    for ch in clean:
        buf += ch
        if effective_char_count(buf) >= max_chars:
            result.append(buf)
            buf = ""
    if buf:
        result.append(buf)
    return result


def apply_sensitive_rewrites(text: str, rewrite_rules: list[RewriteRule] | None = None) -> str:
    rewritten = text
    for rule in _resolved_rewrite_rules(rewrite_rules):
        rewritten = rewritten.replace(rule.source, rule.target)
    return rewritten


def normalize_subtitle_output(text: str, rewrite_rules: list[RewriteRule] | None = None) -> str:
    lines = text.split("\n")
    return "\n".join(_normalize_subtitle_line(line, rewrite_rules=rewrite_rules) for line in lines)


def _normalize_subtitle_line(line: str, rewrite_rules: list[RewriteRule] | None = None) -> str:
    clean_line = strip_subtitle_markup(line)
    clean_line = unicodedata.normalize("NFKC", apply_sensitive_rewrites(clean_line, rewrite_rules=rewrite_rules))
    clean_line = ARABIC_NUMBER_RE.sub(lambda match: _number_to_chinese(match.group(0)), clean_line)
    clean_line = strip_subtitle_punctuation(clean_line)
    return clean_line.replace(" ", "").replace("\u3000", "")  # Remove halfwidth and fullwidth spaces.


def _resolved_rewrite_rules(rewrite_rules: list[RewriteRule] | None) -> list[RewriteRule]:
    if rewrite_rules is not None:
        return rewrite_rules
    return [RewriteRule(source=source, target=target) for source, target in DEFAULT_REWRITE_RULES]


def _number_to_chinese(value: str) -> str:
    if "." in value:
        integer, fraction = value.split(".", 1)
        fraction_text = "".join(CHINESE_DIGITS[int(digit)] for digit in fraction)
        return f"{_integer_to_chinese(integer)}点{fraction_text}"
    return _integer_to_chinese(value)


def _integer_to_chinese(value: str) -> str:
    number = int(value.lstrip("0") or "0")
    if number == 0:
        return CHINESE_DIGITS[0]

    parts: list[str] = []
    unit_index = 0
    need_zero = False
    while number:
        section = number % 10000
        if section == 0:
            need_zero = bool(parts)
        else:
            if need_zero:
                parts.append(CHINESE_DIGITS[0])
                need_zero = False
            parts.append(f"{_section_to_chinese(section)}{SECTION_NUMBER_UNITS[unit_index]}")
            need_zero = section < 1000
        number //= 10000
        unit_index += 1

    result = "".join(reversed(parts)).rstrip(CHINESE_DIGITS[0])
    result = re.sub(f"{CHINESE_DIGITS[0]}+", CHINESE_DIGITS[0], result)
    if result.startswith(f"{CHINESE_DIGITS[1]}{SMALL_NUMBER_UNITS[1]}"):
        result = result[1:]
    return result


def _section_to_chinese(section: int) -> str:
    result = ""
    unit_index = 0
    need_zero = False
    while section:
        digit = section % 10
        if digit == 0:
            if result:
                need_zero = True
        else:
            if need_zero:
                result = f"{CHINESE_DIGITS[0]}{result}"
                need_zero = False
            result = f"{CHINESE_DIGITS[digit]}{SMALL_NUMBER_UNITS[unit_index]}{result}"
        section //= 10
        unit_index += 1
    return result


def _split_ranges(start_ms: int, end_ms: int, segments: list[str]) -> list[tuple[int, int]]:
    if len(segments) == 1:
        return [(start_ms, end_ms)]

    total_duration = max(0, end_ms - start_ms)
    weights = [max(1, effective_char_count(segment)) for segment in segments]
    total_weight = sum(weights)
    ranges: list[tuple[int, int]] = []
    cursor = start_ms

    for idx, weight in enumerate(weights):
        if idx == len(weights) - 1:
            next_ms = end_ms
        else:
            allocated = round(total_duration * weight / total_weight)
            next_ms = min(end_ms, cursor + max(1, allocated))
        ranges.append((cursor, next_ms))
        cursor = next_ms

    return ranges
