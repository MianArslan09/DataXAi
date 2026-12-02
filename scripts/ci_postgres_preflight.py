"""Fail fast when the PostgreSQL servers required by the test suite are unavailable.

Volume 4.9 Gate 1. CI runs this before pytest; developers may run it too, from the
repository root::

    python -m scripts.ci_postgres_preflight

It resolves each server as the test fixtures do:

* Application test server: POSTGRES_HOST, POSTGRES_PORT, POSTGRES_USER and
  POSTGRES_PASSWORD (defaults 127.0.0.1, 5432, dataxai, dataxai). The PostgreSQL
  fixtures create disposable databases, so the role must be able to CREATE DATABASE.
* Source test server: TEST_SOURCE_DATABASE_URL, which must be set when
  DATAXAI_REQUIRE_SOURCE_POSTGRES=1. Otherwise the source tests fall back to the
  configured SOURCE_DATABASE_URL (config.source_database), and so does this check.
  In required mode the URL must name the approved local seeded target; the check is
  shared with the source test fixtures and runs before any connection is attempted.
  Otherwise libpq connection options in the URL query are passed to the driver, as
  SQLAlchemy does; other query options are rejected.

Both servers are required: the approved skip lists allow no skip caused by an
unavailable database. This checks reachability only; pytest still verifies the
source seed contents, which CI loads after this step.

Nothing is created or changed. Output contains only fixed server labels and short
error categories: no host or database names, user names, passwords, URLs or
configuration values are printed.

Exit codes: 0 = every required server is usable; 1 = a required server is not.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Mapping
from typing import TextIO

import psycopg
from decouple import config as decouple_config
from psycopg import pq
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from config.source_database import (
    source_database_url,
    test_source_database_url,
    validate_required_source_test_url,
    validate_test_source_url,
)

CONNECT_TIMEOUT_SECONDS = 3
CREATE_DATABASE_QUERY = "SELECT rolcreatedb OR rolsuper FROM pg_roles WHERE rolname = current_user"
CONNECTION_SETTINGS = {"dbname", "host", "port", "user", "password", "connect_timeout"}
APPLICATION = "application test server"
SOURCE = "source test server"

Check = tuple[bool, str]


def classify(error: Exception) -> str:
    """Summarize a connection error without echoing its text, which may name a role."""
    text = str(error).lower()
    if "authentication failed" in text:
        return "authentication failed"
    if "does not exist" in text:
        return "database or role does not exist"
    if "timeout" in text or "timed out" in text:
        return "connection timed out"
    if "refused" in text or "could not connect" in text or "could not translate" in text:
        return "server unreachable"
    return "connection error (details withheld)"


def check_application_server(read: Callable, connect: Callable) -> Check:
    try:
        with connect(
            dbname="postgres",
            host=read("POSTGRES_HOST", default="127.0.0.1"),
            port=read("POSTGRES_PORT", default="5432"),
            user=read("POSTGRES_USER", default="dataxai"),
            password=read("POSTGRES_PASSWORD", default="dataxai"),
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
        ) as connection:
            row = connection.execute(CREATE_DATABASE_QUERY).fetchone()
    except psycopg.Error as exc:
        return False, f"{APPLICATION}: {classify(exc)}"
    if not row or row[0] is not True:
        return False, f"{APPLICATION}: reachable, but the role cannot CREATE DATABASE"
    return True, f"{APPLICATION}: reachable; the role can create disposable test databases"


def _source_url(environ: Mapping[str, str], read: Callable) -> str | Check:
    """Return the URL the source tests would use, or a failed check."""
    if environ.get("DATAXAI_REQUIRE_SOURCE_POSTGRES") == "1":
        explicit = read("TEST_SOURCE_DATABASE_URL", default="")
        if not explicit:
            return False, (
                f"{SOURCE}: DATAXAI_REQUIRE_SOURCE_POSTGRES=1 "
                "but TEST_SOURCE_DATABASE_URL is not set"
            )
        try:
            return validate_required_source_test_url(explicit, environ)
        except ValueError:
            return False, (
                f"{SOURCE}: TEST_SOURCE_DATABASE_URL is not the approved local seeded "
                "source target (value withheld)"
            )
    explicit = test_source_database_url(read, None)
    if explicit is not None:
        return explicit
    # Build the fallback only when it is needed: its components may be invalid.
    try:
        return source_database_url(read)
    except (ArgumentError, ValueError, TypeError):
        return False, f"{SOURCE}: source configuration is invalid (values withheld)"


def _libpq_options() -> frozenset[str]:
    """Connection keywords libpq itself accepts; excludes Python-only driver arguments."""
    return frozenset(option.keyword.decode() for option in pq.Conninfo.get_defaults())


def _connection_options(url: URL) -> dict[str, str]:
    allowed = _libpq_options() - CONNECTION_SETTINGS
    options = {}
    for key, value in url.query.items():
        if not isinstance(value, str) or key not in allowed:
            raise ValueError("unsupported URL query option")
        options[key] = value
    return options


def check_source_server(environ: Mapping[str, str], read: Callable, connect: Callable) -> Check:
    raw = _source_url(environ, read)
    if isinstance(raw, tuple):
        return raw
    try:
        url = make_url(validate_test_source_url(raw))
        options = _connection_options(url)
    except ValueError:
        return False, f"{SOURCE}: source URL is invalid (value withheld)"
    try:
        with connect(
            **options,
            dbname=url.database,
            host=url.host,
            port=url.port or 5432,
            user=url.username,
            password=url.password,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
        ) as connection:
            connection.execute("SELECT 1").fetchone()
    except psycopg.Error as exc:
        return False, f"{SOURCE}: {classify(exc)}"
    return True, f"{SOURCE}: reachable"


def main(
    argv: list[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    read: Callable = decouple_config,
    connect: Callable = psycopg.connect,
    out: TextIO | None = None,
) -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args(argv)
    environ = os.environ if environ is None else environ
    out = sys.stdout if out is None else out
    results = [
        check_application_server(read, connect),
        check_source_server(environ, read, connect),
    ]
    for ok, message in results:
        print(f"{'OK  ' if ok else 'FAIL'} {message}", file=out)
    if all(ok for ok, _ in results):
        print("PostgreSQL preflight passed.", file=out)
        return 0
    print(
        "PostgreSQL preflight failed: required PostgreSQL is unavailable, "
        "so the required database tests cannot run.",
        file=out,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
