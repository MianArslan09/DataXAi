"""Local development settings. Runs against a real Postgres (via docker-compose)."""

from config.secret_checks import private_secret_key

from .base import *  # noqa: F401,F403

SECRET_KEY = private_secret_key(SECRET_KEY)  # noqa: F405

# Debug pages show internal details, so only this computer may use the dev server.
DEBUG = True
MIDDLEWARE = ["config.middleware.LocalOnlyMiddleware", *MIDDLEWARE]  # noqa: F405

POSTGRES_HOST = config("POSTGRES_HOST", default="localhost")  # noqa: F405
DATABASES["default"]["HOST"] = POSTGRES_HOST  # noqa: F405
