"""Languages shared by Qwen3-ASR and Qwen3-ForcedAligner."""

ASR_LANGUAGES = (
    "Chinese", "Cantonese", "English", "French", "German", "Italian",
    "Japanese", "Korean", "Portuguese", "Russian", "Spanish",
)
DEFAULT_ASR_LANGUAGE = "Chinese"
_ASR_LANGUAGE_NAMES = {language.casefold(): language for language in ASR_LANGUAGES}


def normalize_asr_language(value: str) -> str:
    language = value.strip().casefold()
    if not language:
        return DEFAULT_ASR_LANGUAGE
    if language not in _ASR_LANGUAGE_NAMES:
        raise ValueError(f"不支持的字幕识别语言：{value.strip()}。")
    return _ASR_LANGUAGE_NAMES[language]
