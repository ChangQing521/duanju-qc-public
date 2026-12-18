from __future__ import annotations

from dataclasses import dataclass
import html
import re
import unicodedata


SRT_TIME_RE = re.compile(
    r"(?P<start>\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(?P<end>\d{2}:\d{2}:\d{2},\d{3})"
)
PUNCTUATION_RE = re.compile(r"[\s\W_]+", re.UNICODE)
HTML_TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class SubtitleEntry:
    index: int
    start_ms: int
    end_ms: int
    lines: list[str]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def plain_text(self) -> str:
        return "".join(self.lines)

    @property
    def timecode(self) -> str:
        return f"{ms_to_timecode(self.start_ms)} --> {ms_to_timecode(self.end_ms)}"

    @property
    def display_range(self) -> str:
        return f"{ms_to_display(self.start_ms)} - {ms_to_display(self.end_ms)}"


def parse_srt(content: str) -> list[SubtitleEntry]:
    blocks = re.split(r"\r?\n\s*\r?\n", content.strip())
    entries: list[SubtitleEntry] = []

    for block in blocks:
        lines = [line.rstrip("\r") for line in block.splitlines() if line.strip()]
        if len(lines) < 2:
            continue

        index = int(lines[0].strip()) if lines[0].strip().isdigit() else len(entries) + 1
        timing_line_idx = 1 if SRT_TIME_RE.search(lines[1]) else 0
        match = SRT_TIME_RE.search(lines[timing_line_idx])
        if not match:
            continue

        text_lines = lines[timing_line_idx + 1 :]
        entries.append(
            SubtitleEntry(
                index=index,
                start_ms=timecode_to_ms(match.group("start")),
                end_ms=timecode_to_ms(match.group("end")),
                lines=text_lines,
            )
        )

    return entries


def timecode_to_ms(value: str) -> int:
    hours, minutes, rest = value.split(":")
    seconds, millis = rest.split(",")
    return (
        int(hours) * 3_600_000
        + int(minutes) * 60_000
        + int(seconds) * 1_000
        + int(millis)
    )


def ms_to_timecode(value: int) -> str:
    hours, remainder = divmod(value, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1_000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


def ms_to_display(value: int) -> str:
    minutes, remainder = divmod(value, 60_000)
    seconds, millis = divmod(remainder, 1_000)
    return f"{minutes}分{seconds:02}.{millis:03}秒"


def effective_char_count(line: str) -> int:
    normalized = unicodedata.normalize("NFKC", strip_subtitle_markup(line))
    return len(PUNCTUATION_RE.sub("", normalized))


def strip_subtitle_markup(line: str) -> str:
    return HTML_TAG_RE.sub("", html.unescape(line)).strip()


def strip_subtitle_punctuation(line: str) -> str:
    """Remove every Unicode punctuation code point from subtitle text."""
    normalized = unicodedata.normalize("NFKC", str(line or ""))
    return "".join(
        char for char in normalized if not unicodedata.category(char).startswith("P")
    )


def clean_subtitle_text(line: str) -> str:
    """Return subtitle text safe for final display and file output."""
    clean = strip_subtitle_markup(str(line or ""))
    return strip_subtitle_punctuation(clean)


def sanitize_srt_output(content: str) -> str:
    """Remove punctuation from SRT caption lines while preserving timecodes."""
    entries = parse_srt(str(content or ""))
    blocks: list[str] = []

    for output_index, entry in enumerate(entries, start=1):
        lines = [clean_subtitle_text(line) for line in entry.lines]
        lines = [line for line in lines if line]
        if not lines:
            continue
        blocks.append(f"{output_index}\n{entry.timecode}\n{chr(10).join(lines)}")

    return "\n\n".join(blocks) + ("\n" if blocks else "")


def find_line_length_violations(
    entries: list[SubtitleEntry], max_chars: int = 9
) -> list[dict[str, object]]:
    violations: list[dict[str, object]] = []

    for entry in entries:
        for line_number, line in enumerate(entry.lines, start=1):
            clean_line = strip_subtitle_markup(line)
            count = effective_char_count(clean_line)
            if count > max_chars:
                violations.append(
                    {
                        "subtitle_index": entry.index,
                        "line_number": line_number,
                        "timecode": entry.timecode,
                        "display_range": entry.display_range,
                        "line": clean_line,
                        "effective_chars": count,
                        "max_chars": max_chars,
                    }
                )

    return violations
