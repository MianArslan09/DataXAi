"""Refuse secrets that are missing, weak or published in this repository.

The dev and prod settings call these at startup, so a sample value copied from
`.env.example` stops Django instead of running unnoticed. The error messages name the
setting and the fix, never the value.
"""

from django.core.exceptions import ImproperlyConfigured

MINIMUM_SECRET_KEY_LENGTH = 50

# Values that were committed to this public repository. Anyone can read them, so they
# must never sign a login or protect a database again.
PUBLISHED_SECRET_KEYS = frozenset(
    {
        "dev-insecure-change-me-in-prod-please-really-do",
        "change-me-to-a-real-50-char-random-string",
    }
)
PUBLISHED_DATABASE_PASSWORDS = frozenset({"dataxai", "change-me"})


def private_secret_key(value: str) -> str:
    """Return `value` if it is a private key of a safe length; refuse it otherwise."""
    if (
        value in PUBLISHED_SECRET_KEYS
        or value.startswith("django-insecure-")
        or len(value) < MINIMUM_SECRET_KEY_LENGTH
    ):
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY is missing, shorter than "
            f"{MINIMUM_SECRET_KEY_LENGTH} characters, or a published sample value. "
            "Set a private random key in .env (docs/security-settings.md)."
        )
    return value


def private_database_password(value: str) -> str:
    """Return `value` if it is set and not a published default; refuse it otherwise."""
    if not value or value in PUBLISHED_DATABASE_PASSWORDS:
        raise ImproperlyConfigured(
            "POSTGRES_PASSWORD is missing or a published default. Change the database "
            "role's password and set the same value in .env (docs/security-settings.md)."
        )
    return value
