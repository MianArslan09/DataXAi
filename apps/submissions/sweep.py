"""The worker sweep: recovery and repairs (api-10a-v1 §7.4). Reads never do this.

- Lost worker: a RUNNING execution whose heartbeat is older than
  SUBMISSIONS_STALE_AFTER_SECONDS becomes INTERRUPTED (worker_lost), in one update
  conditional on the token and heartbeat that were read and on there being no
  sealed proof. If the proof is sealed, it becomes SUCCEEDED instead.
- Late-sealed receipt: an INTERRUPTED or FAILED execution whose proof is sealed
  becomes SUCCEEDED (failure fields cleared), in one conditional update.
- Lost dispatch: QUEUED executions older than SUBMISSIONS_QUEUED_RECOVERY_SECONDS
  are returned so the caller can dispatch them again; the conditional claim
  prevents double processing.

- Submission jobs (import mapping S1.2): a RUNNING job started more than
  SUBMISSIONS_JOB_TIMEOUT_SECONDS ago becomes FAILED (worker_lost), conditional on
  its token; QUEUED jobs older than SUBMISSIONS_QUEUED_RECOVERY_SECONDS are returned
  for dispatch like executions. A finished preview of a submission whose processing
  has started loses its sample rows.

The sweep never touches ETL attempts, claims or staging.
"""

from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .mapping import remove_preview_rows
from .models import Execution, SubmissionJob
from .processing import failure

SEALED_AT = "ingestion__completion_proof__sealed_at"


@dataclass
class SweepResult:
    interrupted: list = field(default_factory=list)
    succeeded: list = field(default_factory=list)
    queued: list = field(default_factory=list)
    failed_jobs: list = field(default_factory=list)
    queued_jobs: list = field(default_factory=list)


def _sweep_jobs(now, result):
    timeout_before = now - timedelta(seconds=settings.SUBMISSIONS_JOB_TIMEOUT_SECONDS)
    stale = SubmissionJob.objects.filter(
        state=SubmissionJob.State.RUNNING, started_at__lt=timeout_before
    ).values_list("pk", "worker_token")
    code, _, _, _ = failure("worker_lost")
    for job_id, token in stale:
        if SubmissionJob.objects.filter(
            pk=job_id, state=SubmissionJob.State.RUNNING, worker_token=token
        ).update(state=SubmissionJob.State.FAILED, finished_at=now, failure_code=code):
            result.failed_jobs.append(job_id)
    # A preview that finished after processing started still loses its sample rows.
    started = (
        SubmissionJob.objects.filter(
            kind=SubmissionJob.Kind.PREVIEW,
            state=SubmissionJob.State.SUCCEEDED,
            submission__execution__isnull=False,
            result__rows_removed=False,
        )
        .values_list("submission_id", flat=True)
        .distinct()
    )
    for submission_id in list(started):
        remove_preview_rows(submission_id)
    queued_before = now - timedelta(seconds=settings.SUBMISSIONS_QUEUED_RECOVERY_SECONDS)
    result.queued_jobs = list(
        SubmissionJob.objects.filter(
            state=SubmissionJob.State.QUEUED, requested_at__lt=queued_before
        )
        .order_by("requested_at")
        .values_list("pk", flat=True)
    )


def _sealed(execution_id):
    return Execution.objects.filter(pk=execution_id).values_list(SEALED_AT, flat=True).first()


def interrupt_if_lost(execution_id, token, heartbeat_at):
    """Mark one stale RUNNING execution, only if nothing changed since it was read."""
    unchanged = Execution.objects.filter(
        pk=execution_id,
        state=Execution.State.RUNNING,
        worker_token=token,
        heartbeat_at=heartbeat_at,
    )
    sealed_at = _sealed(execution_id)
    if sealed_at is not None:
        if unchanged.update(state=Execution.State.SUCCEEDED, finished_at=sealed_at):
            return Execution.State.SUCCEEDED
        return None
    code, category, retryable, _ = failure("worker_lost")
    if unchanged.filter(**{f"{SEALED_AT}__isnull": True}).update(
        state=Execution.State.INTERRUPTED,
        finished_at=timezone.now(),
        failure_code=code,
        failure_category=category,
        failure_retryable=retryable,
    ):
        return Execution.State.INTERRUPTED
    return None


def repair_late_seal(execution_id, state):
    """INTERRUPTED/FAILED with a sealed proof -> SUCCEEDED, only if still in `state`."""
    sealed_at = _sealed(execution_id)
    if sealed_at is None:
        return False
    return bool(
        Execution.objects.filter(pk=execution_id, state=state).update(
            state=Execution.State.SUCCEEDED,
            finished_at=sealed_at,
            failure_code="",
            failure_category="",
            failure_retryable=None,
        )
    )


def sweep(now=None):
    now = now or timezone.now()
    result = SweepResult()

    stale_before = now - timedelta(seconds=settings.SUBMISSIONS_STALE_AFTER_SECONDS)
    stale = Execution.objects.filter(
        state=Execution.State.RUNNING, heartbeat_at__lt=stale_before
    ).values_list("pk", "worker_token", "heartbeat_at")
    for execution_id, token, heartbeat_at in stale:
        outcome = interrupt_if_lost(execution_id, token, heartbeat_at)
        if outcome == Execution.State.INTERRUPTED:
            result.interrupted.append(execution_id)
        elif outcome == Execution.State.SUCCEEDED:
            result.succeeded.append(execution_id)

    late = Execution.objects.filter(
        state__in=[Execution.State.INTERRUPTED, Execution.State.FAILED],
        **{f"{SEALED_AT}__isnull": False},
    ).values_list("pk", "state")
    for execution_id, state in late:
        if repair_late_seal(execution_id, state):
            result.succeeded.append(execution_id)

    queued_before = now - timedelta(seconds=settings.SUBMISSIONS_QUEUED_RECOVERY_SECONDS)
    result.queued = list(
        Execution.objects.filter(state=Execution.State.QUEUED, requested_at__lt=queued_before)
        .order_by("requested_at")
        .values_list("pk", flat=True)
    )
    _sweep_jobs(now, result)
    return result
