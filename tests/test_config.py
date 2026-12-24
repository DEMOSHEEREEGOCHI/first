import pytest

import config


def _load_settings():
    from config import load_settings

    return load_settings()


def set_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg-token")
    monkeypatch.setenv("AVIASALES_API_TOKEN", "av-token")


def test_load_settings_reads_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)

    settings = _load_settings()

    assert settings.telegram_bot_token == "tg-token"
    assert settings.aviasales_api_token == "av-token"


def test_load_settings_uses_default_db_path(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)
    monkeypatch.delenv("DB_PATH", raising=False)

    settings = _load_settings()

    assert settings.db_path == "flight_prices.db"


def test_load_settings_reads_db_path_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)
    monkeypatch.setenv("DB_PATH", "custom.db")

    settings = _load_settings()

    assert settings.db_path == "custom.db"


def test_missing_telegram_token_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)

    with pytest.raises(ValueError, match="TELEGRAM_BOT_TOKEN"):
        _load_settings()


def test_missing_aviasales_token_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)
    monkeypatch.delenv("AVIASALES_API_TOKEN", raising=False)

    with pytest.raises(ValueError, match="AVIASALES_API_TOKEN"):
        _load_settings()


def test_load_settings_empty_db_path_falls_back_to_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_required_env(monkeypatch)
    monkeypatch.setenv("DB_PATH", "")

    settings = _load_settings()

    assert settings.db_path == "flight_prices.db"


def test_load_settings_strips_whitespace_from_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_required_env(monkeypatch)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "  tg-token  ")

    settings = _load_settings()

    assert settings.telegram_bot_token == "tg-token"


def test_missing_both_tokens_reports_telegram_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("AVIASALES_API_TOKEN", raising=False)

    with pytest.raises(ValueError, match="TELEGRAM_BOT_TOKEN"):
        _load_settings()


def test_load_settings_uses_default_optional_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_required_env(monkeypatch)

    settings = _load_settings()

    assert settings.request_timeout_seconds == 10.0
    assert settings.max_retries == 3
    assert settings.retry_base_delay_seconds == 1.0


def test_default_metrics_port() -> None:
    assert getattr(config, "DEFAULT_METRICS_PORT", None) == 9101
