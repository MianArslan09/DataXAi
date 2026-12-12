"""Gate B3: the recovery sweep (api-10a-v1 §7.4)."""

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from accounts.models import User
from submissions import sweep as sweep_module
from submissions.models import Execution
from submissions.sweep import interrupt_if_lost, repair_late_seal, sweep
from submissions.tests.factories import make_execution, make_proof, make_submission, make_user

pytestmark = pytest.mark.django_db

FAILURE = {
    "failure_code": "attempt_conflict",
    "failure_category": "TRANSIENT",
    "failure_retryable": True,
}


@pytest.fixture
def new_execution():
    seller = make_user("seller_a")
    manager = make_user("manager", User.Role.DATA_ENGINEER)

    def build(state="QUEUED", seconds_ago=0, sealed=None, **fields):
        moment = timezone.now() - timedelta(seconds=seconds_ago)
        if state == "RUNNING":
            fields.update(worker_token=uuid.uuid4(), started_at=moment, heartbeat_at=moment)
        elif state in ("FAILED", "INTERRUPTED"):
            fields.update(finished_at=moment, **FAILURE)
        elif state == "SUCCEEDED":
            fields.update(finished_at=moment)
        execution = make_execution(make_submission(seller), manager, state=state, **fields)
        Execution.objects.filter(pk=execution.pk).update(requested_at=moment)
        if sealed is not None:
            make_proof(execution.ingestion, sealed=sealed)
        execution.refresh_from_db()
        return execution

    return build


def _state(execution):
    execution.refresh_from_db()
    return execution.state


def test_a_stale_running_execution_is_interrupted(new_execution):
    execution = new_execution("RUNNING", seconds_ago=121)

    result = sweep()

    execution.refresh_from_db()
    assert result.interrupted == [execution.pk]
    assert execution.state == "INTERRUPTED"
    assert (execution.failure_code, execution.failure_category) == ("worker_lost", "TRANSIENT")
    assert execution.failure_retryable is True
    assert execution.finished_at is not None


def test_a_stale_running_execution_with_an_unsealed_proof_is_interrupted(new_execution):
    execution = new_execution("RUNNING", seconds_ago=500, sealed=False)

    sweep()

    assert _state(execution) == "INTERRUPTED"


def test_a_fresh_running_execution_is_left_alone(new_execution):
    execution = new_execution("RUNNING", seconds_ago=60)

    assert sweep().interrupted == []
    assert _state(execution) == "RUNNING"


def test_a_stale_running_execution_with_a_sealed_proof_succeeds(new_execution):
    execution = new_execution("RUNNING", seconds_ago=500, sealed=True)

    result = sweep()

    execution.refresh_from_db()
    assert result.succeeded == [execution.pk]
    assert execution.state == "SUCCEEDED"
    assert execution.finished_at == execution.ingestion.completion_proof.sealed_at


def test_nothing_changes_if_the_worker_beat_after_the_read(new_execution):
    execution = new_execution("RUNNING", seconds_ago=500)
    old_heartbeat = execution.heartbeat_at
    Execution.objects.filter(pk=execution.pk).update(heartbeat_at=timezone.now())

    assert interrupt_if_lost(execution.pk, execution.worker_token, old_heartbeat) is None
    assert _state(execution) == "RUNNING"


def test_nothing_changes_if_another_worker_claimed_it(new_execution):
    execution = new_execution("RUNNING", seconds_ago=500)

    assert interrupt_if_lost(execution.pk, uuid.uuid4(), execution.heartbeat_at) is None
    assert _state(execution) == "RUNNING"


@pytest.mark.parametrize("state", ["FAILED", "INTERRUPTED"])
def test_a_late_sealed_receipt_turns_a_stopped_execution_into_success(new_execution, state):
    execution = new_execution(state, sealed=True)

    result = sweep()

    execution.refresh_from_db()
    assert result.succeeded == [execution.pk]
    assert execution.state == "SUCCEEDED"
    assert (execution.failure_code, execution.failure_category) == ("", "")
    assert execution.failure_retryable is None
    assert execution.finished_at == execution.ingestion.completion_proof.sealed_at


@pytest.mark.parametrize("state", ["FAILED", "INTERRUPTED"])
def test_a_stopped_execution_without_a_sealed_proof_stays_stopped(new_execution, state):
    execution = new_execution(state, sealed=False)

    assert sweep().succeeded == []
    assert repair_late_seal(execution.pk, state) is False
    assert _state(execution) == state


def test_a_late_seal_repair_needs_the_state_it_read(new_execution):
    execution = new_execution("FAILED", sealed=True)

    assert repair_late_seal(execution.pk, "INTERRUPTED") is False
    assert _state(execution) == "FAILED"


def test_old_queued_executions_are_returned_for_dispatch(new_execution):
    older = new_execution("QUEUED", seconds_ago=300)
    old = new_execution("QUEUED", seconds_ago=61)
    new_execution("QUEUED", seconds_ago=10)
    new_execution("SUCCEEDED", seconds_ago=300)

    assert sweep().queued == [older.pk, old.pk]


def test_the_sweep_never_touches_succeeded_executions(new_execution):
    execution = new_execution("SUCCEEDED", seconds_ago=500)

    result = sweep()

    assert result.interrupted == result.succeeded == result.queued == []
    assert _state(execution) == "SUCCEEDED"


def test_the_sweep_does_not_import_etl_write_services():
    source = sweep_module.__loader__.get_source(sweep_module.__name__)
    for name in ("bind_file_ingestion", "complete_bound_ingestion", "TransformationAttempt"):
        assert name not in source
