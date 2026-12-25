"""The one place that decides what state a submission or execution shows (contract §7.2).

The sealed completion proof in the ETL is the source of truth for success:

- a sealed proof means SUCCEEDED and a receipt is available, finished at `sealed_at`;
- a row that says SUCCEEDED without a sealed proof is shown as FAILED with
  `receipt_missing` (INTEGRITY);
- otherwise the stored execution state is shown.

Reads never write: only the worker sweep (gate B3) repairs a stored row.
"""

from dataclasses import dataclass
from datetime import datetime

from django.db.models import F, Q

from .exceptions import InvalidProcessingState
from .models import Execution, Submission

NOT_REQUESTED = "NOT_REQUESTED"
PROCESSING_STATES = (NOT_REQUESTED,) + tuple(Execution.State.values)

# The proof's seal time, reached from a Submission through its execution and ingestion.
SEALED_AT_LOOKUP = "execution__ingestion__completion_proof__sealed_at"

RECEIPT_MISSING_CODE = "receipt_missing"


@dataclass(frozen=True)
class EffectiveState:
    state: str
    receipt_available: bool
    finished_at: datetime | None
    failure_code: str
    failure_category: str
    failure_retryable: bool | None


def effective_state(execution: Execution, sealed_at: datetime | None) -> EffectiveState:
    """The state shown for `execution`, given the seal time of its proof (or None)."""
    if sealed_at is not None:
        return EffectiveState(Execution.State.SUCCEEDED, True, sealed_at, "", "", None)
    if execution.state == Execution.State.SUCCEEDED:
        return EffectiveState(
            Execution.State.FAILED,
            False,
            execution.finished_at,
            RECEIPT_MISSING_CODE,
            Execution.FailureCategory.INTEGRITY,
            False,
        )
    return EffectiveState(
        execution.state,
        False,
        execution.finished_at,
        execution.failure_code,
        execution.failure_category,
        execution.failure_retryable,
    )


def submission_queryset():
    """Submissions with everything the API shows, in one query (no extra per-row reads)."""
    return Submission.objects.select_related(
        "submitted_by", "execution", "import_source", "mapping_version"
    ).annotate(proof_sealed_at=F(SEALED_AT_LOOKUP))


def filter_processing_state(queryset, value: str):
    """Restrict a submission queryset to one effective processing state."""
    if value not in PROCESSING_STATES:
        raise InvalidProcessingState()
    if value == NOT_REQUESTED:
        return queryset.filter(execution__isnull=True)
    if value == Execution.State.SUCCEEDED:
        return queryset.filter(**{f"{SEALED_AT_LOOKUP}__isnull": False})
    if value == Execution.State.FAILED:
        stored = Q(execution__state__in=[Execution.State.FAILED, Execution.State.SUCCEEDED])
    else:
        stored = Q(execution__state=value)
    return queryset.filter(stored, **{f"{SEALED_AT_LOOKUP}__isnull": True})
