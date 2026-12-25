"""
Base settings shared by every environment.
Environment-specific settings (dev/test/prod) import * from this module
and override only what differs. See Volume 1, Section 1.4 for the
layered-architecture rationale behind the apps/ split below.
"""

import sys
from datetime import timedelta
from pathlib import Path

from decouple import Csv, config

from config.source_database import source_database_url

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Local apps live under apps/ and are importable without an "apps." prefix,
# e.g. INSTALLED_APPS = [..., "etl", "healing", ...] not "apps.etl".
sys.path.insert(0, str(BASE_DIR / "apps"))

# No built-in fallback: dev and prod refuse a missing or published key (config/secret_checks.py).
SECRET_KEY = config("DJANGO_SECRET_KEY", default="")
DEBUG = config("DJANGO_DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("DJANGO_ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",  # cancelled logins (Security Gate 3)
    "django_celery_beat",
]

# One app per production module (M1-M7), plus core (shared base classes)
# and accounts (auth/RBAC, technically part of M7 but kept separate because
# the User model has to exist before the first migration ever runs).
LOCAL_APPS = [
    "core",
    "accounts",
    "warehouse",  # Clean Warehouse domain: Customer, Product, OrderLine
    "etl",  # M1
    "validation",  # M2
    "detection",  # M3
    "healing",  # M4
    "forecasting",  # M5 (Prophet half)
    "clv",  # M5 (XGBoost half)
    "nlp",  # M6
    "dashboard",  # M7
    "submissions",  # Volume 10/10a: file submissions and processing (api-10a-v1)
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("POSTGRES_DB", default="dataxai"),
        "USER": config("POSTGRES_USER", default="dataxai"),
        "PASSWORD": config("POSTGRES_PASSWORD", default=""),
        "HOST": config("POSTGRES_HOST", default="db"),
        "PORT": config("POSTGRES_PORT", default="5432"),
    }
}

# M1 ETL - external/upstream source database, SQLAlchemy-managed.
# Deliberately separate from DATABASES["default"] above: that's the
# DataXAi application/warehouse database (Django ORM); this is the
# simulated SME's own upstream system DataXAi reads FROM. The two must
# never be the same connection - see Volume 4.1.
SOURCE_DATABASE_URL = source_database_url(config)

# Where CSV-source files are read from by default (M1's CSV source, Volume 4.2).
ETL_DATA_DIR = config("ETL_DATA_DIR", default=str(BASE_DIR / "data"))
# Provision a private local directory outside the checkout and served roots.
ETL_SNAPSHOT_ROOT = config("ETL_SNAPSHOT_ROOT", default="")
# Row-conversion version activation records (Volume 4.9 Gate 4). Empty means no
# row-conversion version is activated anywhere. Keep it outside the checkout.
ETL_ACTIVATION_DIR = config("ETL_ACTIVATION_DIR", default="")

# Backend API integration, contract api-10a-v1 (docs/backend-api-integration.md).
# The approved single-business scope: one configured business, no business table.
DATAXAI_BUSINESS_ID = config("DATAXAI_BUSINESS_ID", default="dataxai-demo-store")
DATAXAI_BUSINESS_NAME = config("DATAXAI_BUSINESS_NAME", default="DataXAi Demo Store")
# Private folder for uploaded files, outside the checkout and every served root.
# Empty means uploads are refused until it is configured.
SUBMISSIONS_UPLOAD_ROOT = config("SUBMISSIONS_UPLOAD_ROOT", default="")
SUBMISSIONS_MAX_UPLOAD_BYTES = config("SUBMISSIONS_MAX_UPLOAD_BYTES", default=52_428_800, cast=int)
# Security Gate 2: per user in any 24 hours, and the free disk space uploads must leave.
SUBMISSIONS_DAILY_MAX_UPLOADS = config("SUBMISSIONS_DAILY_MAX_UPLOADS", default=50, cast=int)
SUBMISSIONS_DAILY_MAX_BYTES = config("SUBMISSIONS_DAILY_MAX_BYTES", default=1_073_741_824, cast=int)
SUBMISSIONS_MIN_FREE_BYTES = config("SUBMISSIONS_MIN_FREE_BYTES", default=2_147_483_648, cast=int)
SUBMISSIONS_XLSX_MAX_ENTRIES = config("SUBMISSIONS_XLSX_MAX_ENTRIES", default=10_000, cast=int)
SUBMISSIONS_XLSX_MAX_UNCOMPRESSED_BYTES = config(
    "SUBMISSIONS_XLSX_MAX_UNCOMPRESSED_BYTES", default=524_288_000, cast=int
)
SUBMISSIONS_XLSX_MAX_COMPRESSION_RATIO = config(
    "SUBMISSIONS_XLSX_MAX_COMPRESSION_RATIO", default=200, cast=int
)
# "celery" (Docker worker through Redis) or "db_poll" (worker command polling PostgreSQL).
SUBMISSIONS_DISPATCH = config("SUBMISSIONS_DISPATCH", default="db_poll")
# The Gate 4-verified ETL claim lifetime.
SUBMISSIONS_CLAIM_TTL_SECONDS = config("SUBMISSIONS_CLAIM_TTL_SECONDS", default=3600, cast=int)
SUBMISSIONS_HEARTBEAT_SECONDS = config("SUBMISSIONS_HEARTBEAT_SECONDS", default=30, cast=int)
SUBMISSIONS_STALE_AFTER_SECONDS = config("SUBMISSIONS_STALE_AFTER_SECONDS", default=120, cast=int)
# A QUEUED execution older than this is picked up by the worker sweep (lost dispatch).
SUBMISSIONS_QUEUED_RECOVERY_SECONDS = config(
    "SUBMISSIONS_QUEUED_RECOVERY_SECONDS", default=60, cast=int
)
# Import mapping S1.2: a header check or preview running longer than this is failed
# by the sweep (worker_lost). The Seller can ask for a new preview.
SUBMISSIONS_JOB_TIMEOUT_SECONDS = config("SUBMISSIONS_JOB_TIMEOUT_SECONDS", default=600, cast=int)

AUTH_USER_MODEL = "accounts.User"

# Security Gate 2: failed logins allowed in each window (apps/accounts/login_limits.py).
AUTHENTICATION_BACKENDS = ["accounts.login_limits.LoginLimitBackend"]
LOGIN_LIMIT_WINDOW_SECONDS = 900
LOGIN_LIMIT_ACCOUNT_AND_ADDRESS = 10
LOGIN_LIMIT_ADDRESS = 50
LOGIN_LIMIT_ACCOUNT = 100
# How many of our own proxies set X-Forwarded-For. 0 ignores the header.
TRUSTED_PROXY_COUNT = config("TRUSTED_PROXY_COUNT", default=0, cast=int)

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Karachi"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_PAGINATION_CLASS": "core.pagination.StandardResultsPagination",
    "PAGE_SIZE": 25,
    "EXCEPTION_HANDLER": "core.exceptions.custom_exception_handler",
}

# Security Gate 3: each renewal replaces the refresh token and cancels the old one, and a
# password change ends every session of that account.
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=5),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "CHECK_REVOKE_TOKEN": True,
    "TOKEN_REFRESH_SERIALIZER": "accounts.serializers.SessionRefreshSerializer",
}

# Celery - broker/result backend is Redis, matching Table 8's Docker Compose stack.
REDIS_URL = config("REDIS_URL", default="redis://cache:6379/0")
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
# Submissions sweep (api-10a-v1 §7.4). The Docker worker runs it with an embedded beat
# and a file scheduler (docker-compose.yml), so it needs no beat tables. A sweep
# message that waited behind a long job expires instead of piling up.
CELERY_BEAT_SCHEDULE = {
    "submissions-sweep": {
        "task": "submissions.sweep",
        "schedule": 30.0,
        "options": {"expires": 25},
    },
    # Same rhythm for validation requests (docs/validation-api.md).
    "validation-sweep": {
        "task": "validation.sweep",
        "schedule": 30.0,
        "options": {"expires": 25},
    },
    "accounts-flush-expired-tokens": {
        "task": "accounts.flush_expired_tokens",
        "schedule": 3600.0,
        "options": {"expires": 3000},
    },
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": config("REDIS_CACHE_URL", default="redis://cache:6379/1"),
        # Fail quickly: a login must not wait long for an unavailable cache.
        "OPTIONS": {"socket_connect_timeout": 1, "socket_timeout": 1},
    },
    # Login limits count here while Redis is unavailable.
    "login_limits_fallback": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "login-limits-fallback",
        "OPTIONS": {"MAX_ENTRIES": 10_000},
    },
}

# M6 - Groq. Model IDs updated per Volume 1 Section 1.5 (llama-3.x deprecated
# by Groq on 2026-06-17). Real key comes from .env, never committed.
GROQ_API_KEY = config("GROQ_API_KEY", default="")
GROQ_NARRATION_MODEL = config("GROQ_NARRATION_MODEL", default="openai/gpt-oss-120b")
GROQ_CHATBOT_MODEL = config("GROQ_CHATBOT_MODEL", default="openai/gpt-oss-20b")

LOGIN_URL = "/admin/login/"
