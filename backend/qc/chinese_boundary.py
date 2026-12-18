"""Local Chinese word-boundary analysis for subtitle layout.

The statistical tokenizer never writes subtitles.  It only contributes word
spans and legal boundary candidates to the deterministic 9-character planner
in :mod:`qc.asr`.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from qc.runtime import runtime_paths


_PUNCTUATION = set("，。！？；：、,.!?;:（）()《》【】[]‘’“”\"'")
_HANLP_MODEL_NAME = "COARSE_ELECTRA_SMALL_ZH"
_HANLP_MODEL_ID = "hanlp-coarse-electra-small-zh"
_MODEL_LOCK = threading.Lock()
_MODEL: Any | None = None


@dataclass(frozen=True, slots=True)
class BoundarySpan:
    """A tokenizer word span using Python's half-open character offsets."""

    start: int
    end: int
    text: str
    source: str
    confidence: str
    hard: bool = True


@dataclass(frozen=True, slots=True)
class BoundaryAnalysis:
    """Model evidence consumed by the deterministic subtitle planner."""

    text: str
    spans: tuple[BoundarySpan, ...]
    lexical_boundaries: frozenset[int]
    provider: str
    model: str
    degraded: bool = False
    error: str = ""

    def summary(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "model": self.model,
            "degraded": self.degraded,
            "error": self.error,
            "token_count": len(self.spans),
            "protected_span_count": sum(1 for span in self.spans if span.hard),
        }


def _visible_length(text: str) -> int:
    return sum(1 for char in text if char not in _PUNCTUATION and not char.isspace())


def _load_hanlp_tokenizer() -> Any:
    """Load one process-wide CPU tokenizer, downloading it into QC data."""
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    with _MODEL_LOCK:
        if _MODEL is not None:
            return _MODEL

        hanlp_home = runtime_paths().models / "hanlp"
        hanlp_home.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HANLP_HOME", str(hanlp_home))
        os.environ.setdefault("HANLP_VERBOSE", "0")

        import hanlp

        model_url = getattr(hanlp.pretrained.tok, _HANLP_MODEL_NAME)
        _MODEL = hanlp.load(model_url, devices=-1, verbose=False)
        return _MODEL


def _normalise_tokens(result: Any) -> list[str]:
    """Normalise HanLP's string and one-item batch return shapes."""
    if isinstance(result, tuple):
        result = list(result)
    if (
        isinstance(result, list)
        and len(result) == 1
        and isinstance(result[0], (list, tuple))
    ):
        result = list(result[0])
    if not isinstance(result, list):
        raise RuntimeError(f"unexpected tokenizer result: {type(result).__name__}")
    return [str(token) for token in result if str(token)]


def _map_tokens(text: str, tokens: Iterable[str], *, source: str, confidence: str) -> BoundaryAnalysis:
    spans: list[BoundarySpan] = []
    boundaries: set[int] = {0, len(text)}
    cursor = 0
    for token in tokens:
        start = text.find(token, cursor)
        if start < 0 or any(not char.isspace() for char in text[cursor:start]):
            raise RuntimeError(f"tokenizer output cannot be mapped at offset {cursor}: {token!r}")
        end = start + len(token)
        boundaries.update((start, end))
        visible = _visible_length(token)
        # A token longer than the subtitle hard limit cannot be immutable.
        # Its outer edges remain useful candidates and the planner may split it.
        hard = 2 <= visible <= 9 and not all(char in _PUNCTUATION for char in token)
        spans.append(BoundarySpan(start, end, token, source, confidence, hard))
        cursor = end
    if any(not char.isspace() for char in text[cursor:]):
        raise RuntimeError(f"tokenizer output ended before offset {len(text)}")
    return BoundaryAnalysis(
        text=text,
        spans=tuple(spans),
        lexical_boundaries=frozenset(boundaries),
        provider="hanlp",
        model=_HANLP_MODEL_ID,
    )


def _jieba_fallback(text: str, error: Exception | str) -> BoundaryAnalysis:
    spans: list[BoundarySpan] = []
    boundaries: set[int] = {0, len(text)}
    fallback_error = str(error)
    try:
        import jieba

        for token, start, end in jieba.tokenize(text, mode="default", HMM=True):
            clean = str(token).strip()
            if not clean:
                continue
            boundaries.update((int(start), int(end)))
            visible = _visible_length(clean)
            spans.append(BoundarySpan(
                int(start),
                int(end),
                clean,
                "jieba",
                "fallback",
                2 <= visible <= 9 and not all(char in _PUNCTUATION for char in clean),
            ))
        provider, model = "jieba", "jieba-default-hmm"
    except Exception as fallback_exception:
        provider, model = "deterministic", "explicit-terms-only"
        fallback_error = f"{fallback_error}; jieba fallback failed: {fallback_exception}"
    return BoundaryAnalysis(
        text=text,
        spans=tuple(spans),
        lexical_boundaries=frozenset(boundaries),
        provider=provider,
        model=model,
        degraded=True,
        error=fallback_error,
    )


def analyze_chinese_boundaries(
    text: str,
    *,
    tokenizer: Callable[[str], Any] | None = None,
) -> BoundaryAnalysis:
    """Return local word evidence, degrading safely when HanLP is unavailable.

    ``tokenizer`` is an injection seam for regression tests; production uses a
    lazy process-wide HanLP coarse Electra tokenizer on CPU. Set
    ``QC_BOUNDARY_PROVIDER=jieba`` for an immediate operational rollback.
    """
    if not text:
        return BoundaryAnalysis("", (), frozenset({0}), "none", "none")
    provider = os.getenv("QC_BOUNDARY_PROVIDER", "hanlp").strip().lower()
    if tokenizer is None and provider in {"jieba", "legacy", "disabled", "off"}:
        return _jieba_fallback(text, "HanLP disabled by QC_BOUNDARY_PROVIDER")
    try:
        component = tokenizer or _load_hanlp_tokenizer()
        result = component(text)
        return _map_tokens(
            text,
            _normalise_tokens(result),
            source="hanlp",
            confidence="high",
        )
    except Exception as error:
        return _jieba_fallback(text, error)
