"""Gate B3: E1 start, E2 status and E3 receipt (api-10a-v1 §2, §7, §8, §9)."""

import re
import uuid
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from core.serializer_fields import utc_timestamp
from etl.models import StagingIngestion
from submissions import tasks
from submissions.models import Execution
from submissions.tests.factories import (
    make_attempt,
    make_batch,
    make_execution,
    make_proof,
    make_submission,
    make_user,
)

pytestmark = pytest.mark.django_db

UTC_Z = re.compile(r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z\Z")


@pytest.fixture
def seller():
    return make_user("seller_a")


@pytest.fixture
def other_seller():
    return make_user("seller_b")


@pytest.fixture
def manager():
    return make_user("manager", User.Role.DATA_ENGINEER)


@pytest.fixture
def admin():
    return make_user("admin", User.Role.ADMIN)


@pytest.fixture
def submission(seller):
    return make_submission(seller, source_reference="pk_presentation_retail.csv")


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


def start(user, submission_id):
    return client_for(user).post(f"/api/submissions/{submission_id}/execution/", {}, format="json")


def status_of(user, execution_id):
    return client_for(user).get(f"/api/executions/{execution_id}/")


def receipt_of(user, execution_id):
    return client_for(user).get(f"/api/executions/{execution_id}/receipt/")


def error_code(response):
    return response.json()["error"]["code"]


# --- E1 start ------------------------------------------------------------------------


def test_the_manager_starts_processing(manager, submission, settings):
    settings.SUBMISSIONS_DISPATCH = "db_poll"
    response = start(manager, submission.pk)

    assert response.status_code == 202
    execution = Execution.objects.get()
    assert response["Location"] == f"/api/executions/{execution.pk}/"
    body = response.json()
    assert body["id"] == str(execution.pk)
    assert body["submission_id"] == str(submission.pk)
    assert body["ingestion_id"] == str(execution.ingestion_id)
    assert body["state"] == "QUEUED"
    assert body["progress"]["phase"] == "WAITING"
    assert body["requested_by"] == {
        "id": manager.pk,
        "username": "manager",
        "role": "data_engineer",
    }
    assert (body["transformation_version"], body["profile"], body["batch_size"]) == (
        "interpretation-v2",
        "pk-presentation",
        50_000,
    )
    assert body["failure"] is None and body["receipt_available"] is False
    ingestion = execution.ingestion
    assert ingestion.status == StagingIngestion.Status.OPEN
    assert ingestion.initiated_by == manager
    assert (ingestion.source_kind, ingestion.source_reference) == (
        "CSV",
        "pk_presentation_retail.csv",
    )
    assert execution.dispatch_mode == "db_poll"
    assert execution.attempt_count == 0


def test_starting_again_returns_the_same_execution(manager, submission):
    first = start(manager, submission.pk)
    again = start(manager, submission.pk)

    assert again.status_code == 200
    assert again.json()["id"] == first.json()["id"]
    assert Execution.objects.count() == StagingIngestion.objects.count() == 1


@pytest.mark.parametrize("role", [User.Role.BUSINESS_ANALYST, User.Role.ADMIN])
def test_only_the_manager_may_start(role, submission):
    response = start(make_user("someone", role), submission.pk)

    assert response.status_code == 403
    assert error_code(response) == "permission_denied"
    assert Execution.objects.count() == 0


def test_the_role_is_checked_before_the_id(seller):
    response = start(seller, uuid.uuid4())

    assert response.status_code == 403


def test_an_anonymous_start_is_refused(submission):
    response = start(None, submission.pk)

    assert response.status_code == 401
    assert error_code(response) == "not_authenticated"


@pytest.mark.parametrize("value", ["not-a-uuid", str(uuid.uuid4())])
def test_starting_an_unknown_submission_is_not_found(manager, value):
    response = start(manager, value)

    assert response.status_code == 404
    assert error_code(response) == "not_found"


def test_celery_mode_dispatches_after_commit(
    manager, submission, settings, monkeypatch, django_capture_on_commit_callbacks
):
    settings.SUBMISSIONS_DISPATCH = "celery"
    sent = []
    monkeypatch.setattr(tasks, "dispatch_execution", sent.append)

    with django_capture_on_commit_callbacks(execute=True):
        response = start(manager, submission.pk)

    assert response.status_code == 202
    assert sent == [Execution.objects.get().pk]
    assert Execution.objects.get().dispatch_mode == "celery"


def test_a_broker_failure_still_creates_the_execution(
    manager, submission, settings, monkeypatch, django_capture_on_commit_callbacks
):
    settings.SUBMISSIONS_DISPATCH = "celery"

    def broker_down(**kwargs):
        raise ConnectionError("redis unavailable")

    monkeypatch.setattr(tasks.process_execution, "apply_async", broker_down)

    with django_capture_on_commit_callbacks(execute=True):
        response = start(manager, submission.pk)

    assert response.status_code == 202
    assert Execution.objects.get().state == "QUEUED"


def test_db_poll_mode_dispatches_nothing(
    manager, submission, settings, monkeypatch, django_capture_on_commit_callbacks
):
    settings.SUBMISSIONS_DISPATCH = "db_poll"
    monkeypatch.setattr(tasks, "dispatch_execution", pytest.fail)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        start(manager, submission.pk)

    assert callbacks == []


# --- E2 status -----------------------------------------------------------------------


@pytest.fixture
def execution(submission, manager):
    return make_execution(submission, manager)


def _set(execution, **fields):
    Execution.objects.filter(pk=execution.pk).update(**fields)


def _running(execution, heartbeat_seconds_ago=0):
    moment = timezone.now() - timedelta(seconds=heartbeat_seconds_ago)
    _set(
        execution,
        state="RUNNING",
        worker_token=uuid.uuid4(),
        started_at=moment,
        heartbeat_at=moment,
        attempt_count=1,
    )


@pytest.mark.parametrize("role", [User.Role.DATA_ENGINEER, User.Role.ADMIN])
def test_the_manager_and_admin_read_any_execution(role, execution):
    assert status_of(make_user("reader", role), execution.pk).status_code == 200


def test_the_seller_reads_their_own_execution(seller, execution):
    assert status_of(seller, execution.pk).status_code == 200


def test_another_sellers_execution_is_not_found(other_seller, execution):
    response = status_of(other_seller, execution.pk)

    assert response.status_code == 404
    assert error_code(response) == "not_found"
    assert receipt_of(other_seller, execution.pk).status_code == 404


@pytest.mark.parametrize("value", ["nope", str(uuid.uuid4())])
def test_unknown_executions_are_not_found(manager, value):
    assert status_of(manager, value).status_code == 404
    assert receipt_of(manager, value).status_code == 404


def test_running_without_a_proof_is_binding(manager, execution):
    _running(execution)

    body = status_of(manager, execution.pk).json()

    assert body["state"] == "RUNNING"
    assert body["stale"] is False
    assert body["progress"]["phase"] == "BINDING"
    assert body["attempt_count"] == 1
    assert UTC_Z.match(body["started_at"]) and UTC_Z.match(body["heartbeat_at"])
    assert body["finished_at"] is None


def test_progress_counts_staged_and_interpreted_batches(manager, execution):
    _running(execution)
    make_proof(execution.ingestion, sealed=False)
    first = make_batch(execution.ingestion, 0, 50_000, "csv:pk_presentation_retail.csv")
    make_batch(execution.ingestion, 1, 23_432, "csv:pk_presentation_retail.csv")
    make_attempt(first, execution.execution_key)
    make_attempt(
        make_batch(make_execution(make_submission(manager), manager).ingestion, 0, 9),
        execution.execution_key,
    )  # another ingestion's batch is not counted

    progress = status_of(manager, execution.pk).json()["progress"]

    assert progress["phase"] == "PROCESSING"
    assert (progress["batches_staged"], progress["rows_staged"]) == (2, 73_432)
    assert progress["batches_interpreted"] == 1
    assert progress["total_batches"] is None and progress["total_rows"] is None
    zero, one = progress["batches"]
    assert zero["batch_number"] == 0 and zero["rows"] == 50_000
    assert zero["source_name"] == "csv:pk_presentation_retail.csv" and zero["sheet"] is None
    assert zero["interpreted"] is True and UTC_Z.match(zero["interpreted_at"])
    assert UTC_Z.match(zero["staged_at"])
    assert one["interpreted"] is False and one["interpreted_at"] is None


def test_excel_batches_name_their_sheet(manager, seller):
    submission = make_submission(seller, source_reference="book.xlsx", source_kind="EXCEL")
    execution = make_execution(submission, manager)
    _running(execution)
    make_batch(execution.ingestion, 0, 10, "xlsx:sales.csv:Year 2025")

    [batch] = status_of(manager, execution.pk).json()["progress"]["batches"]

    # The ingestion label of the factory is "sales.csv"; the sheet follows its prefix.
    assert batch["sheet"] == "Year 2025"


def test_an_old_heartbeat_is_shown_as_stale(manager, execution):
    _running(execution, heartbeat_seconds_ago=121)

    assert status_of(manager, execution.pk).json()["stale"] is True


def test_a_sealed_execution_shows_its_totals(manager, execution):
    _set(execution, state="SUCCEEDED", finished_at=timezone.now())
    proof = make_proof(execution.ingestion, sealed=True)

    body = status_of(manager, execution.pk).json()

    assert body["state"] == "SUCCEEDED"
    assert body["receipt_available"] is True
    assert body["progress"]["phase"] == "SEALED"
    assert (body["progress"]["total_batches"], body["progress"]["total_rows"]) == (1, 3)
    assert body["finished_at"] == utc_timestamp(proof.sealed_at)


def test_a_failure_is_shown_with_its_fixed_message(manager, execution):
    _set(
        execution,
        state="FAILED",
        finished_at=timezone.now(),
        failure_code="missing_columns",
        failure_category="CONTENT",
        failure_retryable=False,
    )

    body = status_of(manager, execution.pk).json()

    assert body["state"] == "FAILED"
    assert body["progress"]["phase"] == "STOPPED"
    assert body["failure"] == {
        "code": "missing_columns",
        "category": "CONTENT",
        "retryable": False,
        "message": "The file is missing one or more required columns.",
    }


def test_succeeded_without_a_receipt_is_shown_as_failed(manager, execution):
    _set(execution, state="SUCCEEDED", finished_at=timezone.now())

    body = status_of(manager, execution.pk).json()

    assert body["state"] == "FAILED"
    assert body["failure"]["code"] == "receipt_missing"
    assert body["progress"]["phase"] == "STOPPED"
    execution.refresh_from_db()
    assert execution.state == "SUCCEEDED"  # reads never write


def test_the_submission_shows_the_execution_summary(seller, execution):
    body = client_for(seller).get(f"/api/submissions/{execution.submission_id}/").json()

    assert body["processing_state"] == "QUEUED"
    assert body["execution"]["id"] == str(execution.pk)


# --- E3 receipt ----------------------------------------------------------------------


def test_the_receipt_is_read_from_the_sealed_proof(seller, execution):
    _set(execution, state="SUCCEEDED", finished_at=timezone.now())
    proof = make_proof(execution.ingestion, sealed=True)

    response = receipt_of(seller, execution.pk)

    assert response.status_code == 200
    body = response.json()
    assert body["execution_id"] == str(execution.pk)
    assert body["submission_id"] == str(execution.submission_id)
    assert body["ingestion_id"] == str(execution.ingestion_id)
    assert body["source_reference"] == proof.source_reference
    assert body["snapshot_sha256"] == proof.snapshot_sha256
    assert body["snapshot_size_bytes"] == proof.snapshot_size
    assert body["counts"] == {
        "source_rows": 3,
        "staged_rows": 3,
        "source_batches": 1,
        "staged_batches": 1,
        "successful_batches": 1,
        "safe_rows": 2,
        "unresolved_rows": 1,
    }
    assert body["receipt_digest"] == "f" * 64 and body["manifest_digest"] == "e" * 64
    assert UTC_Z.match(body["sealed_at"])


@pytest.mark.parametrize("sealed", [None, False])
def test_the_receipt_is_not_ready_until_sealed(manager, execution, sealed):
    if sealed is not None:
        make_proof(execution.ingestion, sealed=sealed)

    response = receipt_of(manager, execution.pk)

    assert response.status_code == 409
    assert error_code(response) == "receipt_not_ready"
