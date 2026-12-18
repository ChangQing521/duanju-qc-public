from qc.settings import (
    DEFAULT_DEEPSEEK_BASE_URL,
    DEFAULT_DEEPSEEK_MODEL,
    DeepSeekSettings,
    RewriteRule,
    SettingsStore,
    mask_api_key,
)


def test_load_deepseek_settings_returns_defaults_when_file_missing(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")

    settings = store.load_deepseek()

    assert settings.api_key == ""
    assert settings.base_url == DEFAULT_DEEPSEEK_BASE_URL
    assert settings.model == DEFAULT_DEEPSEEK_MODEL
    assert settings.configured is False


def test_load_rewrite_rules_returns_defaults_when_file_missing(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")

    rules = store.load_rewrite_rules()

    assert rules == [RewriteRule(source="死", target="亖"), RewriteRule(source="杀", target="噶")]


def test_save_and_load_deepseek_settings(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")

    store.save_deepseek(
        DeepSeekSettings(
            api_key="sk-test-123456",
            base_url="https://api.deepseek.com",
            model="deepseek-v4-flash",
        )
    )

    settings = store.load_deepseek()
    assert settings.api_key == "sk-test-123456"
    assert settings.base_url == "https://api.deepseek.com"
    assert settings.model == "deepseek-v4-flash"
    assert settings.configured is True


def test_save_and_load_rewrite_rules_supports_phrases_and_filters_empty_sources(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")

    saved = store.save_rewrite_rules(
        [
            RewriteRule(source="垃圾", target="拙物"),
            RewriteRule(source=" 杀 ", target=" 噶 "),
            RewriteRule(source="", target="空规则忽略"),
        ]
    )

    assert saved == [RewriteRule(source="垃圾", target="拙物"), RewriteRule(source="杀", target="噶")]
    assert store.load_rewrite_rules() == saved


def test_mask_api_key_hides_secret_value():
    assert mask_api_key("") == ""
    assert mask_api_key("short") == "****"
    assert mask_api_key("sk-test-abcdef") == "sk-****cdef"


def test_clearing_api_key_preserves_model_and_base_url(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    store.save_deepseek(
        DeepSeekSettings(
            api_key="sk-test-123456",
            base_url="https://custom.example",
            model="deepseek-v4-pro",
        )
    )

    store.save_deepseek(
        DeepSeekSettings(
            api_key="",
            base_url="https://custom.example",
            model="deepseek-v4-pro",
        )
    )

    settings = store.load_deepseek()
    assert settings.api_key == ""
    assert settings.base_url == "https://custom.example"
    assert settings.model == "deepseek-v4-pro"
    assert settings.configured is False
