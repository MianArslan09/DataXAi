"""Security Gate 2: failed logins are limited on the API and the admin login page."""

import pytest
from django.contrib.auth import authenticate
from django.core.cache import caches
from django.test import RequestFactory
from redis.exceptions import ConnectionError as RedisConnectionError
from rest_framework.test import APIClient

from accounts import login_limits
from accounts.models import User

pytestmark = pytest.mark.django_db

URL = "/api/auth/token/"
PASSWORD = "synthetic-Password-1"


@pytest.fixture(autouse=True)
def limits(settings, monkeypatch):
    settings.LOGIN_LIMIT_ACCOUNT_AND_ADDRESS = 3
    settings.LOGIN_LIMIT_ADDRESS = 6
    settings.LOGIN_LIMIT_ACCOUNT = 5
    settings.TRUSTED_PROXY_COUNT = 0
    # A fixed time in the middle of a window, so a test never crosses its edge.
    monkeypatch.setattr(login_limits.time, "time", lambda: 1_800_000_300.0)
    monkeypatch.setattr(login_limits, "_cache_retry_at", 0.0)
    for cache in ("default", login_limits.FALLBACK_CACHE):
        caches[cache].clear()


@pytest.fixture
def user():
    return User.objects.create_user("manager", password=PASSWORD, is_staff=True)


def login(username="manager", password="wrong", address="10.0.0.1", **headers):
    return APIClient().post(
        URL,
        {"username": username, "password": password},
        format="json",
        REMOTE_ADDR=address,
        **headers,
    )


def test_the_correct_password_is_also_refused_after_too_many_failures(user):
    assert [login().status_code for _ in range(3)] == [401, 401, 401]

    response = login(password=PASSWORD)

    assert response.status_code == 429
    assert response.json()["error"] == {
        "code": "login_limited",
        "message": "Too many failed sign-in attempts. Try again in 10 minutes.",
    }
    assert response["Retry-After"] == "600"


def test_the_limit_ends_with_the_window(user, monkeypatch):
    for _ in range(4):
        login()
    monkeypatch.setattr(login_limits.time, "time", lambda: 1_800_000_900.0)
    assert login(password=PASSWORD).status_code == 200


def test_successful_logins_are_not_counted(user):
    assert {login(password=PASSWORD).status_code for _ in range(10)} == {200}


def test_another_address_can_still_sign_in(user):
    for _ in range(4):
        login()
    assert login(password=PASSWORD, address="10.0.0.2").status_code == 200


def test_one_address_cannot_try_many_accounts(user):
    assert {login(username=f"name{n}").status_code for n in range(6)} == {401}
    assert login(username="another").status_code == 429


def test_one_account_is_limited_across_addresses(user):
    statuses = [login(address=f"10.0.1.{n}").status_code for n in range(6)]
    assert statuses == [401] * 5 + [429]


def test_unknown_accounts_get_the_same_answers(user):
    known = [login().status_code for _ in range(4)]
    caches["default"].clear()
    assert [login(username="nobody").status_code for _ in range(4)] == known


def test_changing_the_letter_case_does_not_avoid_the_limit(user):
    for name in ("manager", "Manager", "MANAGER"):
        login(username=name)
    assert login(password=PASSWORD).status_code == 429


def test_the_admin_login_page_is_limited(user, client):
    def admin_login(password):
        return client.post("/admin/login/", {"username": "manager", "password": password})

    for _ in range(3):
        admin_login("wrong")
    assert admin_login(PASSWORD).status_code == 200  # the login form again, not signed in
    assert "_auth_user_id" not in client.session


def test_the_admin_login_page_accepts_a_correct_password(user, client):
    response = client.post("/admin/login/", {"username": "manager", "password": PASSWORD})
    assert response.status_code == 302


def test_server_code_without_a_request_is_not_limited(user):
    for _ in range(5):
        assert authenticate(username="manager", password="wrong") is None
    assert authenticate(username="manager", password=PASSWORD) == user


def test_a_cache_outage_neither_blocks_logins_nor_removes_the_limit(user, monkeypatch):
    calls = []

    class Unavailable:
        def add(self, *args, **kwargs):
            calls.append(args)
            raise RedisConnectionError("unavailable")

    fallback = login_limits.FALLBACK_CACHE
    monkeypatch.setattr(
        login_limits, "caches", {"default": Unavailable(), fallback: caches[fallback]}
    )

    assert login(password=PASSWORD).status_code == 200
    assert [login().status_code for _ in range(3)] == [401, 401, 401]
    assert login(password=PASSWORD).status_code == 429
    assert len(calls) == 1  # The broken cache is not tried again until the retry time.


@pytest.mark.parametrize(
    ("proxies", "remote", "forwarded", "expected"),
    [
        (0, "10.0.0.1", "1.2.3.4", "10.0.0.1"),
        (1, "172.18.0.5", "9.9.9.9, 1.2.3.4", "1.2.3.4"),
        (1, "172.18.0.5", "", "172.18.0.5"),
        (0, "::ffff:10.0.0.1", "", "10.0.0.1"),
        (0, "2001:db8:1:2:3:4:5:6", "", "2001:db8:1:2::/64"),
    ],
)
def test_client_address(settings, proxies, remote, forwarded, expected):
    settings.TRUSTED_PROXY_COUNT = proxies
    request = RequestFactory().get("/", REMOTE_ADDR=remote, HTTP_X_FORWARDED_FOR=forwarded)
    assert login_limits.client_address(request) == expected
