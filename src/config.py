"""Environment-backed application configuration."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
import os

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUSINESS_AS_OF_DATE = date(2026, 11, 16)


@dataclass(frozen=True)
class Settings:
    mysql_host: str
    mysql_port: int
    mysql_user: str
    mysql_password: str
    mysql_database: str
    business_as_of_date: date
    routing_version: str = "routing-v1"
    scoring_version: str = "scoring-v1"
    max_row_count_change_pct: float = 0.50
    max_rejection_rate: float = 0.20


def load_settings(as_of_date: date | None = None) -> Settings:
    """Load settings from the project .env and process environment.

    Process environment variables take precedence over values in .env.
    """
    load_dotenv(PROJECT_ROOT / ".env")

    raw_port = os.getenv("MYSQL_PORT", "3306")
    try:
        mysql_port = int(raw_port)
    except ValueError as exc:
        raise ValueError("MYSQL_PORT must be an integer") from exc

    raw_date = os.getenv("BUSINESS_AS_OF_DATE", DEFAULT_BUSINESS_AS_OF_DATE.isoformat())
    try:
        configured_date = date.fromisoformat(raw_date)
    except ValueError as exc:
        raise ValueError("BUSINESS_AS_OF_DATE must use YYYY-MM-DD format") from exc

    def percentage(name: str, default: float) -> float:
        try:
            value = float(os.getenv(name, str(default)))
        except ValueError as exc:
            raise ValueError(f"{name} must be a number between 0 and 1") from exc
        if not 0 <= value <= 1:
            raise ValueError(f"{name} must be between 0 and 1")
        return value

    return Settings(
        mysql_host=os.getenv("MYSQL_HOST", "localhost"),
        mysql_port=mysql_port,
        mysql_user=os.getenv("MYSQL_USER", ""),
        mysql_password=os.getenv("MYSQL_PASSWORD", ""),
        mysql_database=os.getenv("MYSQL_DATABASE", ""),
        business_as_of_date=as_of_date or configured_date,
        routing_version=os.getenv("ROUTING_VERSION", "routing-v1").strip() or "routing-v1",
        scoring_version=os.getenv("SCORING_VERSION", "scoring-v1").strip() or "scoring-v1",
        max_row_count_change_pct=percentage("MAX_ROW_COUNT_CHANGE_PCT", 0.50),
        max_rejection_rate=percentage("MAX_REJECTION_RATE", 0.20),
    )
