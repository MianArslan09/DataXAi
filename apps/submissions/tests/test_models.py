"""Gate B1: Submission and Execution tables, constraints and migration state."""

import uuid
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from accounts.models import User
from etl import models as etl_models
from submissions.models import SHA256_PATTERN, SOURCE_REFERENCE_PATTERN, Execution, Submission
from submissions.tests.factories import make_execution as _execution
from submissions.tests.factories import make_submission as _submission
from submissions.tests.factories import make_user as _user

pytestmark = pytest.mark.django_db


def _refused(create):
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            create()


@pytest.fixture
def seller():
    return _user("seller_a")


@pytest.fixture
def manager():
    return _user("manager", User.Role.DATA_ENGINEER)


def test_patterns_match_the_etl_label_and_hash_rules():
    assert SOURCE_REFERENCE_PATTERN == etl_models._REFERENCE_PATTERN
    assert SHA256_PATTERN == etl_models._HASH_PATTERN


def test_migration_matches_the_models():
    output = StringIO()
    # --check exits non-zero when the models differ from the migration files.
    call_command(
        "makemigrations", "submissions", check=True, dry_run=True, stdout=output, verbosity=1
    )
    assert "No changes detected" in output.getvalue()


def test_a_valid_submission_and_execution_are_saved(seller, manager):
    submission = _submission(seller)
    execution = _execution(submission, manager)
    execution.refresh_from_db()
    assert execution.state == Execution.State.QUEUED
    assert execution.attempt_count == 0
    assert execution.worker_token is None
    assert submission.execution == execution


@pytest.mark.parametrize(
    "overrides",
    [
        {"source_kind": "POSTGRES"},
        {"source_reference": "_sales.csv"},
        {"source_reference": "../sales.csv"},
        {"content_sha256": "A" * 64},
        {"content_sha256": "a" * 63},
        {"size_bytes": 0},
        {"profile": ""},
        {"storage_path": ""},
    ],
)
def test_invalid_submission_values_are_refused(seller, overrides):
    _refused(lambda: _submission(seller, **overrides))


def test_an_idempotency_key_is_unique_per_user(seller):
    key = uuid.uuid4()
    _submission(seller, client_request_id=key)
    _refused(lambda: _submission(seller, client_request_id=key))
    # The same key from another user and repeated empty keys are allowed.
    _submission(_user("seller_b"), client_request_id=key)
    _submission(seller)
    _submission(seller)
    assert Submission.objects.count() == 4


def test_a_submission_has_at_most_one_execution(seller, manager):
    submission = _submission(seller)
    _execution(submission, manager)
    _refused(lambda: _execution(submission, manager))


def test_an_ingestion_belongs_to_at_most_one_execution(seller, manager):
    first = _execution(_submission(seller), manager)
    _refused(lambda: _execution(_submission(seller), manager, ingestion=first.ingestion))


def test_an_execution_key_is_unique(seller, manager):
    first = _execution(_submission(seller), manager)
    _refused(lambda: _execution(_submission(seller), manager, execution_key=first.execution_key))


def test_records_with_an_execution_cannot_be_deleted(seller, manager):
    execution = _execution(_submission(seller), manager)
    with pytest.raises(ProtectedError):
        execution.submission.delete()
    with pytest.raises(ProtectedError):
        execution.ingestion.delete()


def _now():
    return timezone.now()


VALID_STATES = {
    "RUNNING": lambda: {
        "state": "RUNNING",
        "worker_token": uuid.uuid4(),
        "started_at": _now(),
        "heartbeat_at": _now(),
    },
    "SUCCEEDED": lambda: {"state": "SUCCEEDED", "started_at": _now(), "finished_at": _now()},
    "FAILED": lambda: {
        "state": "FAILED",
        "finished_at": _now(),
        "failure_code": "missing_columns",
        "failure_category": "CONTENT",
        "failure_retryable": False,
    },
    "INTERRUPTED": lambda: {
        "state": "INTERRUPTED",
        "worker_token": uuid.uuid4(),
        "finished_at": _now(),
        "failure_code": "worker_lost",
        "failure_category": "TRANSIENT",
        "failure_retryable": True,
    },
}


@pytest.mark.parametrize("state", sorted(VALID_STATES))
def test_each_lifecycle_state_accepts_its_required_fields(seller, manager, state):
    execution = _execution(_submission(seller), manager, **VALID_STATES[state]())
    assert execution.state == state


INVALID_STATES = [
    {"state": "DONE"},
    {"state": "QUEUED", "worker_token": uuid.uuid4()},
    {"state": "QUEUED", "failure_code": "missing_columns"},
    {"state": "RUNNING", "started_at": _now(), "heartbeat_at": _now()},
    {"state": "RUNNING", "worker_token": uuid.uuid4(), "heartbeat_at": _now()},
    {"state": "RUNNING", "worker_token": uuid.uuid4(), "started_at": _now()},
    {"state": "SUCCEEDED"},
    {"state": "SUCCEEDED", "finished_at": _now(), "failure_code": "internal_error"},
    {
        "state": "FAILED",
        "finished_at": _now(),
        "failure_category": "CONTENT",
        "failure_retryable": False,
    },
    {
        "state": "FAILED",
        "finished_at": _now(),
        "failure_code": "missing_columns",
        "failure_retryable": False,
    },
    {
        "state": "FAILED",
        "finished_at": _now(),
        "failure_code": "missing_columns",
        "failure_category": "CONTENT",
    },
    {
        "state": "INTERRUPTED",
        "failure_code": "worker_lost",
        "failure_category": "TRANSIENT",
        "failure_retryable": True,
    },
    {
        "state": "FAILED",
        "finished_at": _now(),
        "failure_code": "missing_columns",
        "failure_category": "OTHER",
        "failure_retryable": False,
    },
    {"dispatch_mode": "thread"},
    {"batch_size": 0},
    {"transformation_version": ""},
    {"profile": ""},
]


@pytest.mark.parametrize("overrides", INVALID_STATES)
def test_inconsistent_execution_records_are_refused(seller, manager, overrides):
    submission = _submission(seller)
    _refused(lambda: _execution(submission, manager, **overrides))
