"""The execution and receipt bodies (api-10a-v1 §7.3 and §8).

Every number comes from PostgreSQL: the ETL's staged batches, its successful
attempts for this execution, and the sealed completion proof. Nothing is
estimated; totals stay null until the receipt is sealed.
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from core.serializer_fields import utc_timestamp
from etl.models import StagingBatch, TransformationAttempt

from .models import Execution
from .processing import failure
from .state import effective_state

WAITING, BINDING, PROCESSING, SEALED, STOPPED = (
    "WAITING",
    "BINDING",
    "PROCESSING",
    "SEALED",
    "STOPPED",
)


def execution_queryset():
    """Executions with their requester and proof, in one query."""
    return Execution.objects.select_related("requested_by", "ingestion__completion_proof")


def proof_of(execution):
    return getattr(execution.ingestion, "completion_proof", None)


def _user(user):
    return {"id": user.pk, "username": user.username, "role": user.role}


def phase(effective, proof):
    if effective.receipt_available:
        return SEALED
    if effective.state in (Execution.State.FAILED, Execution.State.INTERRUPTED):
        return STOPPED
    if effective.state == Execution.State.QUEUED:
        return WAITING
    return PROCESSING if proof is not None else BINDING


def is_stale(execution, effective, now=None):
    if effective.state != Execution.State.RUNNING or execution.heartbeat_at is None:
        return False
    now = now or timezone.now()
    limit = timedelta(seconds=settings.SUBMISSIONS_STALE_AFTER_SECONDS)
    return execution.heartbeat_at < now - limit


def interpretation_times(execution, batch_ids):
    """batch id -> finish time of this execution's successful interpretation run."""
    if not batch_ids:
        return {}
    return dict(
        TransformationAttempt.objects.filter(
            batch_id__in=batch_ids,
            attempt_key=execution.execution_key,
            status="SUCCEEDED",
        ).values_list("batch_id", "finished_at")
    )


def _sheet(source_name, source_reference):
    prefix = f"xlsx:{source_reference}:"
    return source_name[len(prefix) :] if source_name.startswith(prefix) else None


def progress(execution, effective, proof, source_reference):
    batches = list(
        StagingBatch.objects.filter(ingestion_id=execution.ingestion_id)
        .order_by("batch_number")
        .values("id", "batch_number", "source_name", "row_count", "created_at")
    )
    finished = interpretation_times(execution, [batch["id"] for batch in batches])
    sealed = effective.receipt_available
    return {
        "phase": phase(effective, proof),
        "batches_staged": len(batches),
        "rows_staged": sum(batch["row_count"] for batch in batches),
        "batches_interpreted": sum(1 for batch in batches if batch["id"] in finished),
        "total_batches": proof.source_batches if sealed else None,
        "total_rows": proof.source_rows if sealed else None,
        "batches": [
            {
                "batch_number": batch["batch_number"],
                "source_name": batch["source_name"],
                "sheet": _sheet(batch["source_name"], source_reference),
                "rows": batch["row_count"],
                "staged_at": utc_timestamp(batch["created_at"]),
                "interpreted": batch["id"] in finished,
                "interpreted_at": utc_timestamp(finished.get(batch["id"])),
            }
            for batch in batches
        ],
    }


def execution_body(execution):
    """The execution object of E1 and E2."""
    proof = proof_of(execution)
    effective = effective_state(execution, None if proof is None else proof.sealed_at)
    failure_body = None
    if effective.failure_code:
        code, category, retryable, message = failure(effective.failure_code)
        failure_body = {
            "code": code,
            "category": category,
            "retryable": retryable,
            "message": message,
        }
    return {
        "id": str(execution.pk),
        "submission_id": str(execution.submission_id),
        "ingestion_id": str(execution.ingestion_id),
        "state": effective.state,
        "stale": is_stale(execution, effective),
        "transformation_version": execution.transformation_version,
        "profile": execution.profile,
        "batch_size": execution.batch_size,
        "requested_by": _user(execution.requested_by),
        "requested_at": utc_timestamp(execution.requested_at),
        "started_at": utc_timestamp(execution.started_at),
        "heartbeat_at": utc_timestamp(execution.heartbeat_at),
        "finished_at": utc_timestamp(effective.finished_at),
        "attempt_count": execution.attempt_count,
        "progress": progress(execution, effective, proof, execution.ingestion.source_reference),
        "failure": failure_body,
        "receipt_available": effective.receipt_available,
    }


def receipt_body(execution, proof):
    """The sealed receipt of E3, read directly from the completion proof."""
    return {
        "execution_id": str(execution.pk),
        "submission_id": str(execution.submission_id),
        "ingestion_id": str(execution.ingestion_id),
        "source_kind": proof.source_kind,
        "source_reference": proof.source_reference,
        "snapshot_sha256": proof.snapshot_sha256,
        "snapshot_size_bytes": proof.snapshot_size,
        "transformation_version": proof.transformation_version,
        "profile": execution.profile,
        "batch_size": proof.batch_size,
        "counts": {
            "source_rows": proof.source_rows,
            "staged_rows": proof.staged_rows,
            "source_batches": proof.source_batches,
            "staged_batches": proof.staged_batches,
            "successful_batches": proof.successful_batches,
            "safe_rows": proof.safe_rows,
            "unresolved_rows": proof.unresolved_rows,
        },
        "sealed_at": utc_timestamp(proof.sealed_at),
        "receipt_digest": proof.receipt_digest,
        "manifest_digest": proof.manifest_digest,
    }
