"""Gate B1: R-B role rules and record scoping (api-10a-v1 §2)."""

from unittest.mock import MagicMock

import pytest
from django.contrib.auth.models import AnonymousUser

from accounts.models import User
from core.permissions import IsDataEngineer
from submissions.models import Execution, Submission
from submissions.permissions import (
    CanReadSubmissions,
    CanStartProcessing,
    CanUploadSubmission,
    visible_executions,
    visible_submissions,
)
from submissions.tests.factories import make_execution, make_submission, make_user

pytestmark = pytest.mark.django_db


def _request(user):
    request = MagicMock()
    request.user = user
    return request


@pytest.fixture
def people():
    return {
        "seller_a": make_user("seller_a", User.Role.BUSINESS_ANALYST),
        "seller_b": make_user("seller_b", User.Role.BUSINESS_ANALYST),
        "manager": make_user("manager", User.Role.DATA_ENGINEER),
        "admin": make_user("admin", User.Role.ADMIN),
        "inactive_seller": make_user("old_seller", User.Role.BUSINESS_ANALYST, active=False),
        "inactive_manager": make_user("old_manager", User.Role.DATA_ENGINEER, active=False),
        "unknown": make_user("unknown", "auditor"),
    }


EXPECTED = {
    CanUploadSubmission: {"seller_a", "seller_b"},
    CanStartProcessing: {"manager"},
    CanReadSubmissions: {"seller_a", "seller_b", "manager", "admin"},
}


@pytest.mark.parametrize("permission", list(EXPECTED), ids=lambda p: p.__name__)
def test_each_rule_allows_exactly_the_agreed_roles(people, permission):
    def allows(user):
        return permission().has_permission(_request(user), None)

    allowed = {name for name, user in people.items() if allows(user)}
    assert allowed == EXPECTED[permission]


@pytest.mark.parametrize("permission", list(EXPECTED), ids=lambda p: p.__name__)
def test_anonymous_users_are_refused(permission):
    assert permission().has_permission(_request(AnonymousUser()), None) is False


def test_admin_cannot_upload_or_start_processing_under_r_b(people):
    admin = _request(people["admin"])
    assert CanUploadSubmission().has_permission(admin, None) is False
    assert CanStartProcessing().has_permission(admin, None) is False
    # The project-wide superset rule itself is unchanged elsewhere.
    assert IsDataEngineer().has_permission(admin, None) is True


def test_sellers_see_only_their_own_submissions_and_executions(people):
    mine = make_submission(people["seller_a"])
    theirs = make_submission(people["seller_b"])
    my_run = make_execution(mine, people["manager"])
    their_run = make_execution(theirs, people["manager"])

    seller = people["seller_a"]
    assert list(visible_submissions(Submission.objects.all(), seller)) == [mine]
    assert list(visible_executions(Execution.objects.all(), seller)) == [my_run]

    for reader in ("manager", "admin"):
        user = people[reader]
        assert set(visible_submissions(Submission.objects.all(), user)) == {mine, theirs}
        assert set(visible_executions(Execution.objects.all(), user)) == {my_run, their_run}


@pytest.mark.parametrize("name", ["inactive_seller", "inactive_manager", "unknown"])
def test_inactive_or_unknown_users_see_nothing(people, name):
    make_submission(people["seller_a"])
    user = people[name]
    assert not visible_submissions(Submission.objects.all(), user).exists()


def test_anonymous_users_see_nothing(people):
    make_submission(people["seller_a"])
    assert not visible_submissions(Submission.objects.all(), AnonymousUser()).exists()
