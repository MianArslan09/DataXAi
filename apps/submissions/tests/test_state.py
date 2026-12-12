"""Gate B2: the one effective-state rule (api-10a-v1 §7.2)."""

import uuid
from datetime import datetime, timezone

import pytest

from submissions.exceptions import InvalidProcessingState
from submissions.models import Execution, Submission
from submissions.state import PROCESSING_STATES, effective_state, filter_processing_state

SEALED = datetime(2026, 12, 11, 5, 0, tzinfo=timezone.utc)
FINISHED = datetime(2026, 12, 11, 4, 0, tzinfo=timezone.utc)


def _execution(state, **fields):
    return Execution(id=uuid.uuid4(), state=state, **fields)


def test_the_states_offered_by_the_filter():
    assert PROCESSING_STATES == (
        "NOT_REQUESTED",
        "QUEUED",
        "RUNNING",
        "SUCCEEDED",
        "FAILED",
        "INTERRUPTED",
    )


@pytest.mark.parametrize("state", ["QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "INTERRUPTED"])
def test_a_sealed_proof_always_means_succeeded(state):
    result = effective_state(_execution(state, finished_at=FINISHED), SEALED)

    assert result.state == "SUCCEEDED"
    assert result.receipt_available is True
    assert result.finished_at == SEALED
    assert (result.failure_code, result.failure_category, result.failure_retryable) == (
        "",
        "",
        None,
    )


def test_succeeded_without_a_sealed_proof_is_reported_as_receipt_missing():
    result = effective_state(_execution("SUCCEEDED", finished_at=FINISHED), None)

    assert result.state == "FAILED"
    assert result.receipt_available is False
    assert result.finished_at == FINISHED
    assert result.failure_code == "receipt_missing"
    assert result.failure_category == "INTEGRITY"
    assert result.failure_retryable is False


def test_other_states_are_shown_as_stored():
    execution = _execution(
        "INTERRUPTED",
        finished_at=FINISHED,
        failure_code="worker_lost",
        failure_category="TRANSIENT",
        failure_retryable=True,
    )

    result = effective_state(execution, None)

    assert result.state == "INTERRUPTED"
    assert result.receipt_available is False
    assert (result.failure_code, result.failure_category, result.failure_retryable) == (
        "worker_lost",
        "TRANSIENT",
        True,
    )


@pytest.mark.parametrize("value", ["", "done", "succeeded", "NOT REQUESTED"])
def test_an_unknown_filter_value_is_refused(value):
    with pytest.raises(InvalidProcessingState):
        filter_processing_state(Submission.objects.none(), value)
