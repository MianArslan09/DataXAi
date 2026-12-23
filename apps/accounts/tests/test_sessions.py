"""Security Gate 3: signing out, renewal and password changes end old sessions."""

from datetime import timedelta

import pytest
from django.conf import settings as django_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from accounts.models import User
from accounts.tasks import flush_expired_tokens

pytestmark = pytest.mark.django_db

PASSWORD = "synthetic-Password-1"


@pytest.fixture
def user():
    return User.objects.create_user("seller", password=PASSWORD)


def post(path, **data):
    return APIClient().post(f"/api/auth/{path}/", data, format="json")


def sign_in():
    return post("token", username="seller", password=PASSWORD).json()


def me(access):
    return APIClient().get("/api/auth/me/", HTTP_AUTHORIZATION=f"Bearer {access}").status_code


def test_signing_out_cancels_the_refresh_token(user):
    pair = sign_in()
    response = post("logout", refresh=pair["refresh"])
    assert (response.status_code, response.json()) == (200, {})
    assert post("token/refresh", refresh=pair["refresh"]).status_code == 401


def test_signing_out_ends_only_this_session(user):
    first, second = sign_in(), sign_in()
    post("logout", refresh=first["refresh"])
    assert post("token/refresh", refresh=second["refresh"]).status_code == 200


def test_signing_out_twice_or_with_an_unusable_token_still_succeeds(user):
    pair = sign_in()
    post("logout", refresh=pair["refresh"])
    assert post("logout", refresh=pair["refresh"]).status_code == 200
    assert post("logout", refresh="not-a-token").status_code == 200
    assert post("logout").status_code == 400


def test_renewal_replaces_the_refresh_token(user):
    first = sign_in()
    second = post("token/refresh", refresh=first["refresh"]).json()

    assert me(second["access"]) == 200
    assert second["refresh"] != first["refresh"]
    assert post("token/refresh", refresh=first["refresh"]).status_code == 401
    assert post("token/refresh", refresh=second["refresh"]).status_code == 200


def test_a_password_change_ends_every_session(user):
    pair = sign_in()
    user.set_password("another-synthetic-Password-2")
    user.save()

    assert me(pair["access"]) == 401
    assert post("token/refresh", refresh=pair["refresh"]).status_code == 401


def test_a_deactivated_account_loses_access_at_once(user):
    pair = sign_in()
    User.objects.filter(pk=user.pk).update(is_active=False)

    assert me(pair["access"]) == 401
    assert post("token/refresh", refresh=pair["refresh"]).status_code == 401


def test_a_deleted_account_cannot_renew(user):
    pair = sign_in()
    user.delete()
    assert post("token/refresh", refresh=pair["refresh"]).status_code == 401


def test_the_scheduled_task_deletes_only_expired_records(user):
    sign_in()
    sign_in()
    expired = OutstandingToken.objects.order_by("pk").first()
    OutstandingToken.objects.filter(pk=expired.pk).update(
        expires_at=timezone.now() - timedelta(minutes=1)
    )

    flush_expired_tokens()

    assert OutstandingToken.objects.count() == 1
    assert not OutstandingToken.objects.filter(pk=expired.pk).exists()
    entry = django_settings.CELERY_BEAT_SCHEDULE["accounts-flush-expired-tokens"]
    assert entry["task"] == flush_expired_tokens.name
