"""Security Gate 1: secrets, published ports and the local-only development server."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.test import RequestFactory

from config.middleware import LocalOnlyMiddleware
from config.secret_checks import (
    PUBLISHED_DATABASE_PASSWORDS,
    PUBLISHED_SECRET_KEYS,
    private_database_password,
    private_secret_key,
)

ROOT = Path(__file__).resolve().parents[3]
PRIVATE_KEY = "synthetic-" + "k" * 50
PRIVATE_PASSWORD = "synthetic-private-password"


@pytest.mark.parametrize(
    "value",
    ["", "k" * 49, "django-insecure-" + "k" * 60, *sorted(PUBLISHED_SECRET_KEYS)],
)
def test_unsafe_secret_keys_are_refused_without_showing_them(value):
    with pytest.raises(ImproperlyConfigured) as caught:
        private_secret_key(value)
    assert "DJANGO_SECRET_KEY" in str(caught.value)
    assert not value or value not in str(caught.value)


@pytest.mark.parametrize("value", ["", *sorted(PUBLISHED_DATABASE_PASSWORDS)])
def test_unsafe_database_passwords_are_refused(value):
    with pytest.raises(ImproperlyConfigured, match="POSTGRES_PASSWORD"):
        private_database_password(value)


def test_private_values_are_accepted_unchanged():
    assert private_secret_key(PRIVATE_KEY) == PRIVATE_KEY
    assert private_database_password(PRIVATE_PASSWORD) == PRIVATE_PASSWORD


@pytest.mark.parametrize(
    ("module", "key", "password", "refused"),
    [
        ("dev", PRIVATE_KEY, "dataxai", None),
        ("dev", "", PRIVATE_PASSWORD, "DJANGO_SECRET_KEY"),
        ("prod", PRIVATE_KEY, PRIVATE_PASSWORD, None),
        (
            "prod",
            "change-me-to-a-real-50-char-random-string",
            PRIVATE_PASSWORD,
            "DJANGO_SECRET_KEY",
        ),
        ("prod", PRIVATE_KEY, "dataxai", "POSTGRES_PASSWORD"),
    ],
)
def test_settings_start_only_with_private_secrets(module, key, password, refused):
    # Environment values take priority over any local .env file.
    result = subprocess.run(
        [sys.executable, "-c", f"import config.settings.{module}"],
        cwd=ROOT,
        env={**os.environ, "DJANGO_SECRET_KEY": key, "POSTGRES_PASSWORD": password},
        capture_output=True,
        text=True,
        timeout=60,
    )
    if refused is None:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode != 0
        assert f"ImproperlyConfigured: {refused}" in result.stderr


def test_the_example_file_holds_no_usable_secret():
    values = dict(
        line.split("=", 1)
        for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.startswith("#")
    )
    assert values["DJANGO_SECRET_KEY"] == ""
    assert values["POSTGRES_PASSWORD"] == ""


def test_compose_publishes_databases_and_redis_on_this_computer_only():
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    published = set(re.findall(r'^\s+- "([^"]*:\d+)"\s*$', text, flags=re.MULTILINE))

    # nginx on port 80 is the only entrance meant for other computers.
    assert published == {
        "127.0.0.1:5432:5432",
        "127.0.0.1:5433:5432",
        "127.0.0.1:6379:6379",
        "80:80",
    }
    # ":-" would supply a fallback; ":?" stops Compose when the password is missing.
    assert not re.search(r"\$\{\w*PASSWORD:?-", text)
    assert "${POSTGRES_PASSWORD:?" in text


@pytest.mark.parametrize(
    ("address", "status"),
    [
        ("127.0.0.1", 200),
        ("::1", 200),
        ("::ffff:127.0.0.1", 200),
        ("192.168.1.20", 403),
        ("::ffff:192.168.1.20", 403),
        ("", 403),
    ],
)
def test_the_development_server_answers_this_computer_only(address, status):
    middleware = LocalOnlyMiddleware(lambda request: HttpResponse("ok"))
    # A forged header must not make a remote caller look local.
    request = RequestFactory().get("/", REMOTE_ADDR=address, HTTP_X_FORWARDED_FOR="127.0.0.1")
    assert middleware(request).status_code == status
