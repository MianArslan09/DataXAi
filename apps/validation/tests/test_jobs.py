"""The request queue: claims, failures, lost workers and both dispatch modes."""

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import IntegrityError, OperationalError
from django.utils import timezone

from accounts.models import User
from submissions.tests.factories import make_execution, make_submission, make_user
from validation import jobs, runs, tasks
from validation.codes import FailureCode, RefusalCode
from validation.models import ValidationRequest, ValidationRun
from validation.tests import factories

from .test_row_stage import synthetic

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def gx_present(monkeypatch):
    monkeypatch.setattr(jobs.dataset, "gx_unavailable", lambda: None)


@pytest.fixture
def manager():
    return make_user("manager", User.Role.DATA_ENGINEER)


def queued(manager, ingestion_id=None, age=0):
    return ValidationRequest.objects.create(
        ingestion_id=ingestion_id or factories.sealed_import().pk,
        requested_by=manager,
        queued_at=timezone.now() - timedelta(seconds=age),
    )


def test_only_one_worker_claims_a_request(manager):
    request = queued(manager)
    assert jobs.claim(request.pk) is not None
    assert jobs.claim(request.pk) is None
    assert jobs.run_request(request.pk) is None


def test_the_database_allows_one_active_request_per_import(manager):
    request = queued(manager)
    with pytest.raises(IntegrityError):
        queued(manager, request.ingestion_id)


def test_a_completed_run_from_the_command_line_is_reused(manager, monkeypatch):
    pk = synthetic(monkeypatch)
    done = jobs.service.validate_ingestion(pk)
    request = queued(manager, pk)
    assert jobs.run_request(request.pk) == "SUCCEEDED"
    request.refresh_from_db()
    assert str(request.run_id) == done["run_id"]
    assert ValidationRun.objects.count() == 1


def test_a_run_held_by_another_worker_puts_the_request_back(manager):
    request = queued(manager, age=600)
    held = runs.start_run(request.ingestion_id)
    assert jobs.run_request(request.pk) == "QUEUED"
    request.refresh_from_db()
    assert request.worker_token is None and request.run_id is None
    assert timezone.now() - request.queued_at < timedelta(seconds=30)
    assert jobs.sweep() == []  # not sent again until the recovery wait has passed
    assert runs.completed_run(held.run.pk) is None


def test_a_failed_engine_run_is_linked_and_named(manager, monkeypatch):
    request = queued(manager, synthetic(monkeypatch))

    def fail(*args, **kwargs):
        raise ValueError("private-probe")

    monkeypatch.setattr("validation.row_stage.read_batch", fail)
    assert jobs.run_request(request.pk) == "FAILED"
    request.refresh_from_db()
    assert request.failure_code == "internal_error"
    assert request.run_id == ValidationRun.objects.get(status="FAILED").pk


@pytest.mark.parametrize(
    "error, code",
    [
        (OperationalError("private-probe"), "database_unavailable"),
        (RuntimeError("private-probe"), "internal_error"),
    ],
)
def test_unexpected_errors_store_only_a_fixed_code(manager, monkeypatch, error, code):
    request = queued(manager)

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(jobs.service, "validate_ingestion", fail)
    assert jobs.run_request(request.pk) == "FAILED"
    request.refresh_from_db()
    assert request.failure_code == code and request.run_id is None
    assert "private-probe" not in jobs.failure_message(code)


def test_a_refused_import_names_the_reason(manager):
    ingestion = factories.sealed_import(date_profile=factories.UNREGISTERED_FORM)
    request = queued(manager, ingestion.pk)
    assert jobs.run_request(request.pk) == "FAILED"
    request.refresh_from_db()
    assert request.failure_code == "profile_not_registered"
    assert not ValidationRun.objects.exists()


def test_every_engine_code_has_a_message_or_is_unreachable():
    """The website never asks for a list or a version, so these three cannot occur."""
    unreachable = {
        RefusalCode.LIST_NOT_FOR_PROFILE,
        RefusalCode.LIST_VERSION_NOT_PERMITTED,
        RefusalCode.UNKNOWN_VERSION,
    }
    codes = {*FailureCode, *RefusalCode} - unreachable
    assert {code.value.lower() for code in codes} <= set(jobs.FAILURES)


def test_a_lost_worker_fails_its_request_and_cannot_write_later(manager, settings, monkeypatch):
    request = queued(manager)

    def die(ingestion_id, **kwargs):
        late = timezone.now() + timedelta(seconds=settings.SUBMISSIONS_STALE_AFTER_SECONDS + 5)
        jobs.sweep(late)
        return {"status": "COMPLETE", "run_id": None}

    monkeypatch.setattr(jobs.service, "validate_ingestion", die)
    assert jobs.run_request(request.pk) is None
    request.refresh_from_db()
    assert (request.state, request.failure_code) == ("FAILED", "worker_lost")


def test_a_working_request_is_left_alone_by_the_sweep(manager):
    request = queued(manager)
    jobs.claim(request.pk)
    assert jobs.sweep() == []
    request.refresh_from_db()
    assert request.state == "RUNNING"


@pytest.mark.parametrize("mode, sends", [("celery", 1), ("db_poll", 0)])
def test_the_sweep_task_sends_a_forgotten_request_again(
    manager, settings, monkeypatch, mode, sends
):
    settings.SUBMISSIONS_DISPATCH = mode
    request = queued(manager, age=600)
    sent = []
    monkeypatch.setattr(tasks.process_request, "apply_async", lambda **kw: sent.append(kw["args"]))
    tasks.sweep_requests()
    assert sent == [[str(request.pk)]] * sends


def test_the_task_runs_the_request(manager, monkeypatch):
    request = queued(manager)
    ran = []
    monkeypatch.setattr(tasks.jobs, "run_request", ran.append)
    tasks.process_request(str(request.pk))
    assert ran == [request.pk]


def test_the_poller_runs_imports_first_and_then_validation(manager, settings, monkeypatch):
    settings.SUBMISSIONS_DISPATCH = "db_poll"
    execution = make_execution(make_submission(make_user("seller")), manager)
    request = queued(manager)
    order = []
    base = "submissions.management.commands.run_submission_worker"

    def run_execution(pk):
        order.append(pk)
        type(execution).objects.filter(pk=pk).delete()

    monkeypatch.setattr(f"{base}.run_execution", run_execution)
    monkeypatch.setattr(jobs, "run_request", lambda pk: order.append(pk) or "SUCCEEDED")
    out = StringIO()
    call_command("run_submission_worker", once=True, stdout=out)
    call_command("run_submission_worker", once=True, stdout=out)
    assert order == [execution.pk, request.pk]
    assert f"Validation request {request.pk}: SUCCEEDED." in out.getvalue()
