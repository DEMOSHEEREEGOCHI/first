import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

DEFAULT_DB_PATH = "flight_prices.db"
DEFAULT_REQUEST_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_BASE_DELAY_SECONDS = 1.0
DEFAULT_AVIASALES_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"
DEFAULT_METRICS_PORT = 9101


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    aviasales_api_token: str
    db_path: str
    request_timeout_seconds: float = DEFAULT_REQUEST_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES
    retry_base_delay_seconds: float = DEFAULT_RETRY_BASE_DELAY_SECONDS


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def load_settings() -> Settings:
    return Settings(
        telegram_bot_token=_require_env("TELEGRAM_BOT_TOKEN"),
        aviasales_api_token=_require_env("AVIASALES_API_TOKEN"),
        db_path=os.getenv("DB_PATH", "").strip() or DEFAULT_DB_PATH,
    )
