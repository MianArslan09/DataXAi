"""Gate B3: the worker job (api-10a-v1 §7.4, §7.5, §10).

The accepted ETL services need PostgreSQL, so here they are replaced by fakes that
write what the real services would (a bound proof, then a sealed one). The real
services run against PostgreSQL in the owner rehearsal (R1).
"""

import hashlib
import uuid

import pytest
from django.db import OperationalError
from django.utils import timezone

from accounts.models import User
from etl.exceptions import (
    AmbiguousColumnsError,
    AttemptConflictError,
    AttemptIntegrityError,
    AttemptRegistrationError,
    MalformedSourceError,
    MissingColumnsError,
    SerializationError,
    SourceNotFoundError,
    StagingConflictError,
    StagingIngestionError,
    StagingIntegrityError,
)
from etl.ingestion_completion import CsvScope, ExcelScope
from etl.models import IngestionCompletionProof
from etl.source_snapshots import SnapshotError
from submissions import worker
from submissions.models import Execution
from submissions.processing import PROFILES
from submissions.tests.factories import (
    make_attempt,
    make_batch,
    make_execution,
    make_proof,
    make_submission,
    make_user,
    seal_proof,
)
from submissions.tests.xlsx import xlsx_bytes

pytestmark = pytest.mark.django_db

CSV = b"InvoiceNo,Quantity\n536365,6\n"


@pytest.fixture
def root(tmp_path, settings):
    folder = tmp_path / "uploads"
    folder.mkdir()
    settings.SUBMISSIONS_UPLOAD_ROOT = str(folder)
    return folder


@pytest.fixture
def manager():
    return make_user("manager", User.Role.DATA_ENGINEER)


def _stored(root, user, content=CSV, name="sales.csv", kind="CSV"):
    submission_id = uuid.uuid4()
    path = root / str(submission_id) / name
    path.parent.mkdir()
    path.write_bytes(content)
    return make_submission(
        user,
        id=submission_id,
        source_reference=name,
        source_kind=kind,
        size_bytes=len(content),
        content_sha256=hashlib.sha256(content).hexdigest(),
        storage_path=f"{submission_id}/{name}",
    )


@pytest.fixture
def execution(root, manager):
    submission = _stored(root, make_user("seller_a"))
    return make_execution(submission, manager)


@pytest.fixture
def etl(monkeypatch):
    """Fake ETL services that record their calls and write proofs like the real ones."""
    calls = {"bind": [], "complete": []}

    def activation_time(version):
        return None

    def bind_file_ingestion(**kwargs):
        calls["bind"].append(kwargs)
        ingestion = Execution.objects.get(ingestion_id=kwargs["ingestion_id"]).ingestion
        return make_proof(ingestion, sealed=False)

    def complete_bound_ingestion(**kwargs):
        calls["complete"].append(kwargs)
        return seal_proof(IngestionCompletionProof.objects.get(pk=kwargs["ingestion_id"]))

    monkeypatch.setattr(worker, "activation_time", activation_time)
    monkeypatch.setattr(worker, "bind_file_ingestion", bind_file_ingestion)
    monkeypatch.setattr(worker, "complete_bound_ingestion", complete_bound_ingestion)
    return calls


def _fail_with(monkeypatch, exc):
    def complete_bound_ingestion(**kwargs):
        raise exc

    monkeypatch.setattr(worker, "complete_bound_ingestion", complete_bound_ingestion)


# --- Claim ---------------------------------------------------------------------------


def test_a_claim_takes_a_queued_execution_once(execution):
    token = worker.claim(execution.pk)

    execution.refresh_from_db()
    assert token is not None
    assert execution.state == "RUNNING"
    assert execution.worker_token == token
    assert execution.attempt_count == 1
    assert execution.started_at is not None and execution.heartbeat_at is not None
    assert worker.claim(execution.pk) is None


def test_an_execution_that_is_not_queued_is_left_alone(execution, etl):
    worker.claim(execution.pk)

    assert worker.run_execution(execution.pk) is None
    assert etl["bind"] == etl["complete"] == []


# --- Success -------------------------------------------------------------------------


def test_a_csv_is_bound_and_completed(execution, etl, root, settings):
    assert worker.run_execution(execution.pk) == "SUCCEEDED"

    execution.refresh_from_db()
    proof = IngestionCompletionProof.objects.get(pk=execution.ingestion_id)
    assert execution.state == "SUCCEEDED"
    assert execution.finished_at == proof.sealed_at
    assert (execution.failure_code, execution.failure_category) == ("", "")
    [bind] = etl["bind"]
    assert bind["ingestion_id"] == execution.ingestion_id
    assert bind["input_path"] == root / execution.submission.storage_path
    assert bind["scope"] == CsvScope(filename="sales.csv", batch_size=50_000)
    assert bind["execution_key"] == execution.execution_key
    assert bind["profile"] == PROFILES["pk-presentation"]
    assert bind["transformation_version"] == "interpretation-v2"
    assert bind["expected_sha256"] == execution.submission.content_sha256
    assert etl["complete"] == [
        {
            "ingestion_id": execution.ingestion_id,
            "claim_ttl_seconds": settings.SUBMISSIONS_CLAIM_TTL_SECONDS,
        }
    ]


def test_an_xlsx_is_bound_with_every_sheet(root, manager, etl):
    submission = _stored(root, make_user("seller_a"), xlsx_bytes(), "book.xlsx", "EXCEL")
    execution = make_execution(submission, manager)

    assert worker.run_execution(execution.pk) == "SUCCEEDED"
    assert etl["bind"][0]["scope"] == ExcelScope(filename="book.xlsx", batch_size=50_000)


def test_an_existing_proof_is_not_bound_again(execution, etl):
    make_proof(execution.ingestion, sealed=False)

    assert worker.run_execution(execution.pk) == "SUCCEEDED"
    assert etl["bind"] == []
    assert len(etl["complete"]) == 1


def test_an_unsealed_result_is_a_missing_receipt(execution, etl, monkeypatch):
    monkeypatch.setattr(
        worker,
        "complete_bound_ingestion",
        lambda **kwargs: IngestionCompletionProof.objects.get(pk=kwargs["ingestion_id"]),
    )

    assert worker.run_execution(execution.pk) == "FAILED"
    execution.refresh_from_db()
    assert (execution.failure_code, execution.failure_category) == ("receipt_missing", "INTEGRITY")


# --- Preflight -----------------------------------------------------------------------


def _failure(execution):
    execution.refresh_from_db()
    return (
        execution.state,
        execution.failure_code,
        execution.failure_category,
        execution.failure_retryable,
    )


def test_processing_is_refused_before_activation(execution, etl, monkeypatch):
    def not_activated(version):
        raise AttemptRegistrationError("not activated")

    monkeypatch.setattr(worker, "activation_time", not_activated)

    assert worker.run_execution(execution.pk) == "FAILED"
    assert _failure(execution) == ("FAILED", "etl_not_activated", "CONFIGURATION", False)
    assert etl["bind"] == etl["complete"] == []


def test_a_missing_upload_is_refused(execution, etl, root):
    (root / execution.submission.storage_path).unlink()

    worker.run_execution(execution.pk)

    assert _failure(execution)[:3] == ("FAILED", "upload_missing", "CONFIGURATION")
    assert etl["bind"] == []


def test_an_unset_upload_folder_is_a_missing_upload(execution, etl, settings):
    settings.SUBMISSIONS_UPLOAD_ROOT = ""

    worker.run_execution(execution.pk)

    assert _failure(execution)[1] == "upload_missing"


@pytest.mark.parametrize("content", [CSV + b"536366,1\n", b"X" * len(CSV)])
def test_a_changed_upload_is_refused(execution, etl, root, content):
    (root / execution.submission.storage_path).write_bytes(content)

    worker.run_execution(execution.pk)

    assert _failure(execution)[:3] == ("FAILED", "upload_changed", "CONFIGURATION")
    assert etl["bind"] == []


def test_an_unsafe_workbook_is_refused_again_by_the_worker(root, manager, etl, settings):
    submission = _stored(root, make_user("seller_a"), xlsx_bytes(), "book.xlsx", "EXCEL")
    execution = make_execution(submission, manager)
    settings.SUBMISSIONS_XLSX_MAX_ENTRIES = 1

    worker.run_execution(execution.pk)

    assert _failure(execution)[:3] == ("FAILED", "malformed_source", "CONTENT")
    assert etl["bind"] == []


# --- Failure mapping -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("exc", "code", "category", "retryable"),
    [
        (MissingColumnsError(), "missing_columns", "CONTENT", False),
        (AmbiguousColumnsError(), "ambiguous_columns", "CONTENT", False),
        (MalformedSourceError(), "malformed_source", "CONTENT", False),
        (SourceNotFoundError(), "upload_missing", "CONFIGURATION", False),
        (SnapshotError(), "snapshot_unavailable", "CONFIGURATION", False),
        (SerializationError(), "serialization_error", "INTEGRITY", False),
        (StagingConflictError(), "staging_conflict", "INTEGRITY", False),
        (StagingIngestionError(), "staging_ingestion_error", "INTEGRITY", False),
        (StagingIntegrityError(), "staging_integrity_error", "INTEGRITY", False),
        (AttemptIntegrityError(), "attempt_integrity_error", "INTEGRITY", False),
        (AttemptRegistrationError(), "attempt_registration_error", "INTEGRITY", False),
        (AttemptConflictError(), "attempt_conflict", "TRANSIENT", True),
        (OperationalError("connection lost"), "database_unavailable", "TRANSIENT", True),
        (RuntimeError("secret detail"), "internal_error", "INTERNAL", False),
    ],
)
def test_etl_errors_become_fixed_codes(execution, etl, monkeypatch, exc, code, category, retryable):
    _fail_with(monkeypatch, exc)

    assert worker.run_execution(execution.pk) == "FAILED"
    assert _failure(execution) == ("FAILED", code, category, retryable)
    assert execution.finished_at is not None


@pytest.mark.parametrize(
    ("attempt_code", "code"),
    [("TYPE_CONVERSION_ERROR", "type_conversion_error"), ("OTHER", "attempt_failed")],
)
def test_a_failed_batch_interpretation_is_named_by_its_attempt(
    execution, etl, monkeypatch, attempt_code, code
):
    _fail_with(monkeypatch, StagingIntegrityError("Bound execution did not interpret"))
    monkeypatch.setattr(worker, "failed_attempt_code", lambda execution: attempt_code)

    worker.run_execution(execution.pk)

    assert _failure(execution)[1] == code


def test_the_failed_attempt_of_this_execution_is_found(execution, manager):
    batch = make_batch(execution.ingestion, 0, 3)
    make_attempt(batch, uuid.uuid4(), status="FAILED")  # another execution's attempt
    assert worker.failed_attempt_code(execution) is None

    make_attempt(make_batch(execution.ingestion, 1, 3), execution.execution_key, "FAILED")
    assert worker.failed_attempt_code(execution) == "TYPE_CONVERSION_ERROR"


# --- Ownership -----------------------------------------------------------------------


def test_a_worker_that_lost_ownership_writes_nothing(execution, etl, monkeypatch):
    def taken_over(**kwargs):
        # The sweep declared this worker lost while the ETL was still running.
        Execution.objects.filter(pk=execution.pk).update(
            state="INTERRUPTED",
            finished_at=timezone.now(),
            failure_code="worker_lost",
            failure_category="TRANSIENT",
            failure_retryable=True,
        )
        raise AttemptConflictError()

    monkeypatch.setattr(worker, "complete_bound_ingestion", taken_over)

    assert worker.run_execution(execution.pk) is None
    assert _failure(execution) == ("INTERRUPTED", "worker_lost", "TRANSIENT", True)


def test_a_heartbeat_refreshes_only_while_owned(execution):
    token = worker.claim(execution.pk)
    Execution.objects.filter(pk=execution.pk).update(heartbeat_at=timezone.now().replace(year=2020))
    heartbeat = worker.Heartbeat(execution.pk, token, 30)

    assert heartbeat.beat() is True
    execution.refresh_from_db()
    assert execution.heartbeat_at.year != 2020

    Execution.objects.filter(pk=execution.pk).update(worker_token=uuid.uuid4())
    assert heartbeat.beat() is False
    assert heartbeat.lost is True


def test_a_heartbeat_thread_stops_cleanly(execution):
    heartbeat = worker.Heartbeat(execution.pk, uuid.uuid4(), 30)
    heartbeat.start()
    heartbeat.finish()

    assert not heartbeat.is_alive()
