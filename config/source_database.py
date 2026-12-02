"""Source-only connection configuration; independent of Django's database."""

import os

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

REQUIRED_SOURCE_TARGET_ERROR = (
    "Required source tests need the explicit local seeded test target; URL withheld."
)


def source_database_url(config):
    """Keep explicit URLs authoritative; otherwise encode component credentials."""
    explicit = config("SOURCE_DATABASE_URL", default="")
    if explicit:
        return explicit
    return URL.create(
        "postgresql+psycopg",
        username=config("SOURCE_POSTGRES_USER", default="dataxai_source"),
        password=config("SOURCE_POSTGRES_PASSWORD", default=""),
        host=config("SOURCE_POSTGRES_HOST", default="127.0.0.1"),
        port=config("SOURCE_POSTGRES_PORT", default=5433, cast=int),
        database=config("SOURCE_POSTGRES_DB", default="dataxai_source"),
    ).render_as_string(hide_password=False)


def test_source_database_url(config, source_url):
    """An explicitly supplied test URL must never fall back on failure."""
    return config("TEST_SOURCE_DATABASE_URL", default=source_url)


def validate_test_source_url(url):
    """Reject invalid explicit configuration without echoing credential values."""
    try:
        parsed = make_url(url)
        if parsed.get_backend_name() != "postgresql" or not parsed.host or not parsed.database:
            raise ValueError
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError
    except (ArgumentError, ValueError, TypeError):
        raise ValueError("Invalid PostgreSQL source test configuration; URL withheld") from None
    return url


def validate_required_source_test_url(url, environ=None):
    """Accept only the local seeded source target that required-mode source tests use.

    Shared by the source test fixtures and the CI PostgreSQL preflight so that both
    reject the same targets before any connection is attempted.
    """
    environ = os.environ if environ is None else environ
    if not url:
        raise ValueError(REQUIRED_SOURCE_TARGET_ERROR)
    validate_test_source_url(url)
    parsed = make_url(url)
    if (
        parsed.drivername != "postgresql+psycopg"
        or parsed.host not in {"localhost", "127.0.0.1", "::1"}
        or parsed.port != 5433
        or parsed.database != "dataxai_source"
        or parsed.username != "dataxai_source"
        or parsed.query
        or any(environ.get(key) for key in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS"))
    ):
        raise ValueError(REQUIRED_SOURCE_TARGET_ERROR)
    return url
