"""Limit repeated failed logins (Security Gate 2).

The limit sits in the authentication backend, so it covers the API login and the Django
admin login page alike. Only failed attempts count: a successful login takes its own
attempt back. An attempt is counted before the password is checked, so parallel guesses
cannot slip past the limit.

Counts are kept in the shared cache (Redis). If Redis is unavailable, this process
counts in its own memory, so an outage neither blocks logins nor removes the limit.
"""

import hashlib
import ipaddress
import logging
import time

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.core.cache import caches
from django.core.exceptions import PermissionDenied
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

WAIT_ATTRIBUTE = "login_wait_seconds"
FALLBACK_CACHE = "login_limits_fallback"
# After a cache failure, wait before trying it again so each login is not slowed down.
CACHE_RETRY_SECONDS = 30

_cache_retry_at = 0.0


def _with_cache(operation):
    global _cache_retry_at
    if time.monotonic() >= _cache_retry_at:
        try:
            return operation(caches["default"])
        except (RedisError, OSError):
            _cache_retry_at = time.monotonic() + CACHE_RETRY_SECONDS
            logger.error("Login limits: shared cache unavailable; counting in this process.")
    return operation(caches[FALLBACK_CACHE])


def _increment(key, seconds):
    def operation(cache):
        cache.add(key, 0, timeout=seconds)
        return cache.incr(key)

    return _with_cache(operation)


def _decrement(key):
    def operation(cache):
        try:
            cache.decr(key)
        except ValueError:
            pass  # The count expired or was kept in the other cache.

    _with_cache(operation)


def client_address(request) -> str:
    """The caller's address. X-Forwarded-For is used only behind our own proxies.

    Callers can write anything in that header, so with no trusted proxy it is ignored.
    An IPv6 caller usually controls a whole /64 network, which counts as one address.
    """
    address = request.META.get("REMOTE_ADDR", "")
    proxies = settings.TRUSTED_PROXY_COUNT
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if proxies > 0 and forwarded:
        hops = [hop.strip() for hop in forwarded.split(",")]
        address = hops[-min(proxies, len(hops))]
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return address
    if parsed.version == 6:
        if parsed.ipv4_mapped:
            return str(parsed.ipv4_mapped)
        return str(ipaddress.ip_network((parsed, 64), strict=False))
    return str(parsed)


def _rules(username, address):
    account = str(username).strip().casefold()
    return (
        ("account_and_address", f"{account}\0{address}", settings.LOGIN_LIMIT_ACCOUNT_AND_ADDRESS),
        ("address", address, settings.LOGIN_LIMIT_ADDRESS),
        ("account", account, settings.LOGIN_LIMIT_ACCOUNT),
    )


class LoginLimitBackend(ModelBackend):
    """Django's username and password check, refused after too many failed attempts."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(get_user_model().USERNAME_FIELD)
        # Without a request this is trusted server code, not a login attempt.
        if request is None or username is None or password is None:
            return super().authenticate(request, username=username, password=password, **kwargs)

        window = settings.LOGIN_LIMIT_WINDOW_SECONDS
        now = time.time()
        counted = []
        for rule, identity, limit in _rules(username, client_address(request)):
            # Hashed, so the cache never holds usernames or addresses.
            digest = hashlib.sha256(identity.encode("utf-8", "surrogatepass")).hexdigest()
            key = f"login-limit:{rule}:{digest}:{int(now // window)}"
            if _increment(key, 2 * window) > limit:
                setattr(request, WAIT_ATTRIBUTE, max(1, int(window - now % window)))
                logger.warning("Login refused: too many failed attempts (%s limit).", rule)
                raise PermissionDenied()
            counted.append(key)

        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is not None:
            for key in counted:
                _decrement(key)
        return user

    async def aauthenticate(self, request, username=None, password=None, **kwargs):
        # ModelBackend has a separate async path, which would skip the limit.
        return await sync_to_async(self.authenticate)(
            request, username=username, password=password, **kwargs
        )
