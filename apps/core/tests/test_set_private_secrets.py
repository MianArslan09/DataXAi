"""scripts/set_private_secrets.py replaces published secrets without showing them."""

import psycopg
import pytest
from decouple import Config, RepositoryEnv
from scripts.set_private_secrets import main

from config.secret_checks import private_database_password, private_secret_key

PUBLISHED = (
    "# keep this comment\nDJANGO_SECRET_KEY=change-me-to-a-real-50-char-random-string\n"
    "POSTGRES_PASSWORD=dataxai\nOTHER='kept value'\n"
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "OTHER"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def env_file(tmp_path):
    path = tmp_path / ".env"
    path.write_text(PUBLISHED, encoding="utf-8")
    return path


def run(path, change_password):
    return main(["--env-file", str(path)], change_password=change_password)


def test_published_values_are_replaced_and_never_printed(env_file, capsys):
    changes = []

    assert run(env_file, lambda env, new: changes.append((env("POSTGRES_PASSWORD"), new))) == 0

    env = Config(RepositoryEnv(str(env_file)))
    key, password = env("DJANGO_SECRET_KEY"), env("POSTGRES_PASSWORD")
    assert private_secret_key(key) and private_database_password(password)
    assert changes == [("dataxai", password)]
    assert "# keep this comment" in env_file.read_text(encoding="utf-8")
    assert env("OTHER") == "kept value"
    output = "".join(capsys.readouterr())
    assert key not in output and password not in output
    assert [item.name for item in env_file.parent.iterdir()] == [".env"]


def test_a_second_run_changes_nothing(env_file):
    run(env_file, lambda env, new: None)
    before = env_file.read_bytes()
    assert run(env_file, lambda env, new: pytest.fail("The role must not change.")) == 0
    assert env_file.read_bytes() == before


def test_a_database_failure_leaves_the_file_unchanged(env_file):
    def refuse(env, new):
        raise psycopg.OperationalError("unavailable")

    before = env_file.read_bytes()
    assert run(env_file, refuse) == 1
    assert env_file.read_bytes() == before
    assert [item.name for item in env_file.parent.iterdir()] == [".env"]


def test_terminal_variables_that_hide_the_file_are_refused(env_file, monkeypatch):
    monkeypatch.setenv("POSTGRES_PASSWORD", "from-the-terminal")
    with pytest.raises(SystemExit, match="POSTGRES_PASSWORD"):
        run(env_file, lambda env, new: pytest.fail("The role must not change."))
