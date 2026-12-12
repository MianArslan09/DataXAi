"""Gate B1: /api/auth/me/ adds full_name and the single business (api-10a-v1 §3)."""

from datetime import datetime, timezone

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import User

pytestmark = pytest.mark.django_db


def _me(user):
    client = APIClient()
    client.force_authenticate(user)
    response = client.get("/api/auth/me/")
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize(
    "role", [User.Role.BUSINESS_ANALYST, User.Role.DATA_ENGINEER, User.Role.ADMIN]
)
def test_every_role_gets_the_configured_business(role):
    user = User.objects.create_user(username=f"user_{role}", password="x", role=role)
    body = _me(user)
    assert body["business"] == {"id": "dataxai-demo-store", "name": "DataXAi Demo Store"}
    assert body["role"] == role


@override_settings(DATAXAI_BUSINESS_ID="lahore-shop", DATAXAI_BUSINESS_NAME="Lahore Shop")
def test_the_business_comes_from_settings():
    user = User.objects.create_user(username="seller_a", password="x")
    assert _me(user)["business"] == {"id": "lahore-shop", "name": "Lahore Shop"}


def test_full_name_falls_back_to_the_username():
    user = User.objects.create_user(username="seller_a", password="x")
    assert _me(user)["full_name"] == "seller_a"


def test_full_name_uses_the_account_names():
    user = User.objects.create_user(
        username="seller_a", password="x", first_name="Ayesha", last_name="Khan"
    )
    assert _me(user)["full_name"] == "Ayesha Khan"


def test_existing_fields_are_unchanged_and_date_joined_is_utc():
    user = User.objects.create_user(username="seller_a", password="x", email="a@example.com")
    body = _me(user)
    assert set(body) == {
        "id",
        "username",
        "email",
        "role",
        "is_active",
        "date_joined",
        "full_name",
        "business",
    }
    assert body["id"] == user.id
    assert body["is_active"] is True
    assert body["date_joined"].endswith("Z")
    parsed = datetime.fromisoformat(body["date_joined"].replace("Z", "+00:00"))
    assert parsed.tzinfo == timezone.utc
    assert abs((parsed - user.date_joined).total_seconds()) < 0.001
