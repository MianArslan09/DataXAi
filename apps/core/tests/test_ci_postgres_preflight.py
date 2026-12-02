"""Volume 4.9 Gate 1: the PostgreSQL preflight. No real database is contacted."""

import io

import psycopg
import pytest
from scripts import ci_postgres_preflight as preflight

PASSWORD = "synthetic-password-never-printed"
ROLE = "synthetic_role_never_printed"
SOURCE_URL = f"postgresql+psycopg://{ROLE}:{PASSWORD}@localhost:5433/dataxai_source"
# The only target required mode accepts: the local seeded source database.
REQUIRED_URL = f"postgresql+psycopg://dataxai_source:{PASSWORD}@localhost:5433/dataxai_source"
# As in CI, where the source database name, role and password share one value.
CI_REQUIRED_URL = "postgresql+psycopg://dataxai_source:dataxai_source@localhost:5433/dataxai_source"
SHARED_VALUE_URL = f"postgresql+psycopg://{PASSWORD}:{PASSWORD}@localhost:5433/{PASSWORD}"
REQUIRED = {"DATAXAI_REQUIRE_SOURCE_POSTGRES": "1"}


class FakeConnection:
    def __init__(self, row=(True,)):
        self.row = row
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def execute(self, query):
        self.queries.append(query)
        return self

    def fetchone(self):
        return self.row


class FakeConnect:
    """Stands in for psycopg.connect; each call returns or raises the next outcome."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _healthy(application=None):
    """Both servers answer: the application server first, then the source server."""
    return FakeConnect(application or FakeConnection(), FakeConnection())


def _run(connect, *, values=None, environ=None):
    settings = {"POSTGRES_PASSWORD": PASSWORD, **(values or {})}

    def read(key, default=None, cast=None):
        # Mirrors python-decouple: the cast also applies to the default.
        value = settings.get(key, default)
        return cast(value) if cast else value

    out = io.StringIO()
    code = preflight.main([], environ=environ or {}, read=read, connect=connect, out=out)
    return code, out.getvalue()


def _assert_no_secrets(output):
    for value in (PASSWORD, ROLE, "postgresql", "dataxai_source", "localhost", "127.0.0.1"):
        assert value not in output


def test_both_servers_available_passes_with_fixed_labels():
    application = FakeConnection()
    connect = _healthy(application)
    code, output = _run(connect, values={"TEST_SOURCE_DATABASE_URL": SOURCE_URL})
    assert code == 0
    assert connect.calls[0] == {
        "dbname": "postgres",
        "host": "127.0.0.1",
        "port": "5432",
        "user": "dataxai",
        "password": PASSWORD,
        "connect_timeout": 3,
    }
    assert application.queries == [preflight.CREATE_DATABASE_QUERY]
    assert output.splitlines() == [
        "OK   application test server: reachable; the role can create disposable test databases",
        "OK   source test server: reachable",
        "PostgreSQL preflight passed.",
    ]
    _assert_no_secrets(output)


def test_application_settings_come_from_the_fixture_variables():
    connect = _healthy()
    values = {"POSTGRES_HOST": "localhost", "POSTGRES_PORT": "15432", "POSTGRES_USER": ROLE}
    code, output = _run(connect, values=values)
    assert code == 0
    assert connect.calls[0]["host"] == "localhost"
    assert connect.calls[0]["port"] == "15432"
    assert connect.calls[0]["user"] == ROLE
    _assert_no_secrets(output)


@pytest.mark.parametrize("outcome", ["success", "failure"])
def test_url_supplied_as_application_host_is_never_printed(outcome):
    first = FakeConnection() if outcome == "success" else psycopg.OperationalError(SOURCE_URL)
    connect = FakeConnect(first, FakeConnection())
    code, output = _run(connect, values={"POSTGRES_HOST": SOURCE_URL, "POSTGRES_PORT": PASSWORD})
    assert code == (0 if outcome == "success" else 1)
    _assert_no_secrets(output)


def test_role_without_create_database_permission_fails():
    code, output = _run(_healthy(FakeConnection(row=(False,))))
    assert code == 1
    assert "FAIL application test server: reachable, but the role cannot CREATE DATABASE" in output
    assert "PostgreSQL preflight failed" in output


@pytest.mark.parametrize(
    ("error", "category"),
    [
        ("connection failed: Connection refused (0x0000274D/10061)", "server unreachable"),
        (f'password authentication failed for user "{ROLE}"', "authentication failed"),
        ("connection timeout expired", "connection timed out"),
        (f'database "x" does not exist; role "{ROLE}"', "database or role does not exist"),
        (f"unexpected failure for {ROLE} using {PASSWORD}", "connection error (details withheld)"),
    ],
)
def test_unavailable_application_server_fails_without_echoing_details(error, category):
    code, output = _run(FakeConnect(psycopg.OperationalError(error), FakeConnection()))
    assert code == 1
    assert f"FAIL application test server: {category}" in output
    _assert_no_secrets(output)


@pytest.mark.parametrize("outcome", ["success", "failure"])
@pytest.mark.parametrize(
    ("url", "environ", "shared_value"),
    [
        (CI_REQUIRED_URL, REQUIRED, "dataxai_source"),
        (SHARED_VALUE_URL, {}, PASSWORD),
    ],
    ids=["ci-required", "optional"],
)
def test_source_database_name_equal_to_the_password_is_never_printed(
    url, environ, shared_value, outcome
):
    second = FakeConnection() if outcome == "success" else psycopg.OperationalError("timeout")
    connect = FakeConnect(FakeConnection(), second)
    code, output = _run(connect, values={"TEST_SOURCE_DATABASE_URL": url}, environ=environ)
    assert code == (0 if outcome == "success" else 1)
    assert connect.calls[1]["dbname"] == connect.calls[1]["password"] == shared_value
    assert shared_value not in output
    _assert_no_secrets(output)


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (
            {"SOURCE_POSTGRES_USER": ROLE, "SOURCE_POSTGRES_PASSWORD": PASSWORD},
            {"host": "127.0.0.1", "port": 5433, "dbname": "dataxai_source"},
        ),
        (
            {"SOURCE_DATABASE_URL": f"postgresql+psycopg://{ROLE}:{PASSWORD}@db.test:6543/src"},
            {"host": "db.test", "port": 6543, "dbname": "src"},
        ),
    ],
    ids=["source-components", "source-database-url"],
)
def test_optional_source_check_uses_the_configured_source_like_the_tests(values, expected):
    connect = _healthy()
    code, output = _run(connect, values=values)
    assert code == 0
    assert connect.calls[1] == {
        **expected,
        "user": ROLE,
        "password": PASSWORD,
        "connect_timeout": 3,
    }
    assert "OK   source test server: reachable" in output
    _assert_no_secrets(output)


def test_explicit_test_url_does_not_build_an_invalid_fallback():
    connect = _healthy()
    values = {"TEST_SOURCE_DATABASE_URL": SOURCE_URL, "SOURCE_POSTGRES_PORT": f"x{PASSWORD}"}
    code, output = _run(connect, values=values)
    assert code == 0
    assert connect.calls[1]["port"] == 5433
    _assert_no_secrets(output)


def test_invalid_fallback_configuration_fails_with_a_fixed_message():
    connect = _healthy()
    code, output = _run(connect, values={"SOURCE_POSTGRES_PORT": f"x{PASSWORD}"})
    assert code == 1
    assert "FAIL source test server: source configuration is invalid (values withheld)" in output
    assert len(connect.calls) == 1
    _assert_no_secrets(output)


def test_url_query_options_are_passed_to_the_driver():
    connect = _healthy()
    url = f"{SOURCE_URL}?sslmode=disable&application_name=preflight"
    code, output = _run(connect, values={"TEST_SOURCE_DATABASE_URL": url})
    assert code == 0
    assert connect.calls[1]["sslmode"] == "disable"
    assert connect.calls[1]["application_name"] == "preflight"
    _assert_no_secrets(output)


def test_required_source_server_is_checked_without_printing_credentials():
    source = FakeConnection()
    connect = FakeConnect(FakeConnection(), source)
    code, output = _run(
        connect,
        values={"TEST_SOURCE_DATABASE_URL": REQUIRED_URL, "SOURCE_DATABASE_URL": "ignored"},
        environ=REQUIRED,
    )
    assert code == 0
    assert connect.calls[1] == {
        "dbname": "dataxai_source",
        "host": "localhost",
        "port": 5433,
        "user": "dataxai_source",
        "password": PASSWORD,
        "connect_timeout": 3,
    }
    assert source.queries == ["SELECT 1"]
    _assert_no_secrets(output)


@pytest.mark.parametrize(
    ("url", "extra_environ"),
    [
        (SOURCE_URL, {}),
        (REQUIRED_URL.replace("localhost", "db.test"), {}),
        (REQUIRED_URL.replace(":5433", ":5432"), {}),
        (f"postgresql+psycopg://dataxai_source:{PASSWORD}@localhost:5433/other", {}),
        (REQUIRED_URL.replace("postgresql+psycopg", "postgresql"), {}),
        (f"{REQUIRED_URL}?sslmode=disable", {}),
        (REQUIRED_URL, {"PGHOSTADDR": "192.0.2.1"}),
        (REQUIRED_URL, {"PGSERVICE": "elsewhere"}),
        (REQUIRED_URL, {"PGOPTIONS": "-c search_path=elsewhere"}),
    ],
    ids=[
        "other-role",
        "remote-host",
        "application-port",
        "other-database",
        "default-driver",
        "query-option",
        "pghostaddr-override",
        "pgservice-override",
        "pgoptions-override",
    ],
)
def test_required_mode_rejects_unapproved_target_before_connecting(url, extra_environ):
    connect = _healthy()
    code, output = _run(
        connect, values={"TEST_SOURCE_DATABASE_URL": url}, environ={**REQUIRED, **extra_environ}
    )
    assert code == 1
    assert (
        "FAIL source test server: TEST_SOURCE_DATABASE_URL is not the approved local seeded "
        "source target (value withheld)"
    ) in output
    assert len(connect.calls) == 1  # the application server only: no source attempt
    _assert_no_secrets(output)


def test_required_source_server_without_test_url_fails_without_fallback():
    connect = _healthy()
    code, output = _run(connect, values={"SOURCE_DATABASE_URL": SOURCE_URL}, environ=REQUIRED)
    assert code == 1
    assert "TEST_SOURCE_DATABASE_URL is not set" in output
    assert len(connect.calls) == 1


@pytest.mark.parametrize(
    "url",
    [
        f"mysql://{ROLE}:{PASSWORD}@localhost/db",
        f"{PASSWORD}-not-a-url",
        "postgresql://",
        f"{SOURCE_URL}?sslmode=disable&sslmode=require",
        f"{SOURCE_URL}?host={PASSWORD}",
        f"{SOURCE_URL}?context={PASSWORD}",
        f"{SOURCE_URL}?autocommit=true",
        f"{SOURCE_URL}?not_a_libpq_option=1",
    ],
    ids=[
        "other-backend",
        "not-a-url",
        "no-host",
        "repeated-option",
        "clashing-option",
        "python-only-context",
        "python-only-autocommit",
        "unknown-option",
    ],
)
def test_invalid_source_url_fails_without_echoing_it(url):
    connect = _healthy()
    code, output = _run(connect, values={"TEST_SOURCE_DATABASE_URL": url})
    assert code == 1
    assert "FAIL source test server: source URL is invalid (value withheld)" in output
    assert len(connect.calls) == 1
    _assert_no_secrets(output)


def test_unreachable_source_server_fails():
    connect = FakeConnect(FakeConnection(), psycopg.OperationalError("connection timeout expired"))
    code, output = _run(connect, values={"TEST_SOURCE_DATABASE_URL": SOURCE_URL})
    assert code == 1
    assert "FAIL source test server: connection timed out" in output
    _assert_no_secrets(output)
