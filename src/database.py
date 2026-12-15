"""MySQL connection setup using SQLAlchemy and PyMySQL."""

from sqlalchemy import URL, create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from src.config import Settings


def create_mysql_engine(settings: Settings) -> Engine:
    """Create a reusable MySQL engine; credentials are supplied by configuration."""
    missing = [
        name
        for name, value in (
            ("MYSQL_USER", settings.mysql_user),
            ("MYSQL_PASSWORD", settings.mysql_password),
            ("MYSQL_DATABASE", settings.mysql_database),
        )
        if not value
    ]
    if missing:
        raise ValueError("Missing required database setting(s): " + ", ".join(missing))

    url = URL.create(
        drivername="mysql+pymysql",
        username=settings.mysql_user,
        password=settings.mysql_password,
        host=settings.mysql_host,
        port=settings.mysql_port,
        database=settings.mysql_database,
        query={"charset": "utf8mb4"},
    )
    return create_engine(url, pool_pre_ping=True)


def verify_connection(engine: Engine) -> None:
    """Run a lightweight connectivity check and report actionable errors."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        detail = getattr(exc, "orig", None) or exc
        raise ConnectionError(
            "Could not connect to MySQL. Check that the server is reachable and "
            "MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, and "
            f"MYSQL_DATABASE are correct. Driver detail: {detail}"
        ) from exc
